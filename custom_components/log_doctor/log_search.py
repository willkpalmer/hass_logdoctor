"""Searching every log for some text, for the panel's Search page.

The logs searched are the ones the scans read, but all of each, not just
what's new and not just warnings and errors:

- home-assistant.log, and home-assistant.log.1 (the previous run's);
- on Home Assistant OS / Supervised, every log on Settings → System → Logs:
  Supervisor, Host, DNS, Audio, CLI, Multicast and each add-on's - as much
  of each as the Supervisor gives (SEARCH_LOG_LINES lines, the newest).

Matching is a plain substring (any case, unless asked) or a regular
expression. Each match comes with its line's time and level where the line
(or the log entry it's part of, for a traceback line) says, the lines
around it, and where in the line the match is, to highlight it. The newest
MAX_PER_SOURCE matches of each log are returned, newest first, with how
many there are in all.
"""
from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .hassio_client import (
    async_fetch_log_text,
    async_list_all_sources,
    supervisor_available,
    supervisor_unavailable_reason,
)
from .log_parser import line_timestamp

_LOGGER = logging.getLogger(__name__)

# Lines asked of the Supervisor for each of its logs (the scans ask for
# fewer: they only need what's new).
SEARCH_LOG_LINES = 20_000
# Matches returned per log, and in all.
MAX_PER_SOURCE = 500
MAX_RESULTS = 2_000
# Lines shown around each match.
CONTEXT_LINES = 2
# A line is cut to this length (with its matches still in it).
MAX_LINE = 2_000
MAX_SPANS = 20

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")
_LEVEL_RE = re.compile(r"^\S+ \S+ (DEBUG|INFO|WARNING|ERROR|CRITICAL) ")
_HA_ENTRY_RE = re.compile(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\.\d{3} (?:DEBUG|INFO|WARNING|ERROR|CRITICAL) ")


class SearchError(ValueError):
    """The query can't be searched for (e.g. a broken regular expression)."""


def compile_query(query: str, *, case_sensitive: bool = False, regex: bool = False) -> re.Pattern[str]:
    query = query.strip("\r\n")
    if not query.strip():
        raise SearchError("Type something to search for")
    flags = 0 if case_sensitive else re.IGNORECASE
    try:
        return re.compile(query if regex else re.escape(query), flags)
    except re.error as err:
        raise SearchError(f"Not a valid regular expression: {err}") from err


@dataclass
class SourceResult:
    id: str
    name: str
    lines: int = 0
    matches: int = 0
    error: str | None = None
    results: list[dict[str, Any]] = field(default_factory=list)

    def summary(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "lines": self.lines,
            "matches": self.matches,
            "shown": len(self.results),
            "error": self.error,
        }


def _iso(when: datetime | None) -> str | None:
    if when is None:
        return None
    if when.tzinfo is None:
        when = when.replace(tzinfo=dt_util.get_default_time_zone())
    return when.isoformat()


def search_lines(
    source_id: str, name: str, lines: list[str], pattern: re.Pattern[str], *, ha_format: bool = False
) -> SourceResult:
    """The matches in one log's lines, newest (last) first."""
    result = SourceResult(id=source_id, name=name, lines=len(lines))
    clean = [_ANSI_RE.sub("", line.rstrip("\r\n")) for line in lines]
    hits = [index for index, line in enumerate(clean) if pattern.search(line)]
    result.matches = len(hits)
    for index in reversed(hits[-MAX_PER_SOURCE:]):
        line = clean[index]
        # A traceback line's time and level are its entry's, a few lines up.
        header = line
        if ha_format and not _HA_ENTRY_RE.match(line):
            for back in range(index - 1, max(-1, index - 200), -1):
                if _HA_ENTRY_RE.match(clean[back]):
                    header = clean[back]
                    break
        level = _LEVEL_RE.match(header)
        shown = line[:MAX_LINE]
        result.results.append(
            {
                "source": source_id,
                "line": index + 1,
                "time": _iso(line_timestamp(header)),
                "level": level.group(1) if level else None,
                "text": shown,
                "cut": len(line) > MAX_LINE,
                "spans": [[m.start(), m.end()] for m in pattern.finditer(shown) if m.end() > m.start()][:MAX_SPANS],
                "before": [text[:MAX_LINE] for text in clean[max(0, index - CONTEXT_LINES):index]],
                "after": [text[:MAX_LINE] for text in clean[index + 1:index + 1 + CONTEXT_LINES]],
            }
        )
    return result


def _read_lines(path: str) -> list[str] | None:
    try:
        with open(path, encoding="utf-8", errors="replace") as handle:
            return handle.readlines()
    except FileNotFoundError:
        return None


def _search_files(files: list[tuple[str, str, str]], pattern: re.Pattern[str]) -> list[SourceResult]:
    results = []
    for source_id, name, path in files:
        try:
            lines = _read_lines(path)
        except OSError as err:
            results.append(SourceResult(id=source_id, name=name, error=str(err)))
            continue
        if lines is None:
            continue  # e.g. no previous log yet
        results.append(search_lines(source_id, name, lines, pattern, ha_format=True))
    return results


async def async_search_logs(
    hass: HomeAssistant,
    query: str,
    *,
    log_path: str,
    case_sensitive: bool = False,
    regex: bool = False,
    include_supervisor: bool = True,
) -> dict[str, Any]:
    """Search every log for query; raises SearchError for a bad query."""
    pattern = compile_query(query, case_sensitive=case_sensitive, regex=regex)
    started = dt_util.utcnow()
    files = [("ha", "Home Assistant", log_path), ("ha_previous", "Home Assistant (previous run)", f"{log_path}.1")]
    found = await hass.async_add_executor_job(_search_files, files, pattern)

    supervisor = include_supervisor and supervisor_available(hass)
    if supervisor:
        sources = await async_list_all_sources(hass)
        texts = await asyncio.gather(
            *(async_fetch_log_text(hass, log_source, max_lines=SEARCH_LOG_LINES) for log_source, _name in sources)
        )
        for (log_source, name), text in zip(sources, texts, strict=True):
            source_id = log_source.removesuffix("/logs")
            if text is None:
                found.append(SourceResult(id=source_id, name=name, error="Couldn't read this log"))
                continue
            found.append(
                await hass.async_add_executor_job(
                    search_lines, source_id, name, text.splitlines(), pattern
                )
            )

    results = [item for source in found for item in source.results]
    # Newest first across logs; lines without a time after those with one.
    results.sort(key=lambda r: r["time"] or "", reverse=True)
    truncated = len(results) > MAX_RESULTS or any(s.matches > len(s.results) for s in found)
    return {
        "query": query,
        "case_sensitive": case_sensitive,
        "regex": regex,
        "supervisor": supervisor,
        # A Supervisor install whose logs couldn't be searched, and why.
        "supervisor_unavailable": supervisor_unavailable_reason(hass) if include_supervisor else None,
        "searched_at": started.isoformat(),
        "took_ms": int((dt_util.utcnow() - started).total_seconds() * 1000),
        "sources": [source.summary() for source in found],
        "results": results[:MAX_RESULTS],
        "truncated": truncated,
        "total": sum(source.matches for source in found),
    }
