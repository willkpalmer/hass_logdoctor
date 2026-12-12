"""Searching every log (the panel's Search page)."""
from __future__ import annotations

import pytest

from custom_components.log_doctor.log_search import SearchError, async_search_logs, compile_query

LOG = """\
2026-12-12 08:00:01.123 INFO (MainThread) [homeassistant.core] Starting Home Assistant
2026-12-12 08:00:02.456 ERROR (MainThread) [homeassistant.components.zha] Zigbee coordinator failed
Traceback (most recent call last):
  File "zha.py", line 3, in setup
TimeoutError: ZIGBEE radio timed out
2026-12-12 08:00:03.000 WARNING (MainThread) [custom_components.foo] Something else
"""


async def test_search_finds_lines_in_both_logs(hass, tmp_path):
    log = tmp_path / "home-assistant.log"
    log.write_text(LOG)
    (tmp_path / "home-assistant.log.1").write_text(
        "2026-12-11 22:00:00.000 INFO (MainThread) [homeassistant.components.zha] zigbee ok\n"
    )
    result = await async_search_logs(hass, "zigbee", log_path=str(log), include_supervisor=False)
    assert result["total"] == 3
    assert {s["id"]: s["matches"] for s in result["sources"]} == {"ha": 2, "ha_previous": 1}
    # Newest first; a traceback line has its entry's time and level.
    first = result["results"][0]
    assert first["text"] == "TimeoutError: ZIGBEE radio timed out"
    assert first["level"] == "ERROR" and first["time"].startswith("2026-12-12T08:00:02")
    assert first["spans"] == [[14, 20]]
    assert first["before"][-1].startswith("  File") and first["after"][0].startswith("2026-12-12 08:00:03")
    assert result["results"][-1]["source"] == "ha_previous"

    exact = await async_search_logs(hass, "ZIGBEE", log_path=str(log), case_sensitive=True, include_supervisor=False)
    assert exact["total"] == 1
    regex = await async_search_logs(hass, r"zigbee (ok|radio)", log_path=str(log), regex=True, include_supervisor=False)
    assert regex["total"] == 2
    # Special characters are plain text unless it's a regular expression.
    assert (await async_search_logs(hass, "(MainThread)", log_path=str(log), include_supervisor=False))["total"] == 4


async def test_missing_log_and_bad_queries(hass, tmp_path):
    result = await async_search_logs(hass, "x", log_path=str(tmp_path / "nope.log"), include_supervisor=False)
    assert result["sources"] == [] and result["total"] == 0
    with pytest.raises(SearchError):
        compile_query("   ")
    with pytest.raises(SearchError):
        compile_query("(unclosed", regex=True)


async def test_supervisor_and_addon_logs(hass, tmp_path, monkeypatch):
    from custom_components.log_doctor import log_search

    async def sources(_hass):
        return [("host/logs", "Host"), ("addons/core_mosquitto/logs", "Mosquitto broker"), ("dns/logs", "DNS")]

    texts = {
        "host/logs": "2026-12-12 07:59:00.000+00:00 homeassistant kernel: \x1b[31mzigbee dongle reset\x1b[0m\n",
        "addons/core_mosquitto/logs": "1765526400: New client connected (zigbee2mqtt)\nnothing here\n",
        "dns/logs": None,
    }

    async def fetch(_hass, path, max_lines):
        assert max_lines == log_search.SEARCH_LOG_LINES
        return texts[path]

    monkeypatch.setattr(log_search, "supervisor_available", lambda _hass: True)
    monkeypatch.setattr(log_search, "async_list_all_sources", sources)
    monkeypatch.setattr(log_search, "async_fetch_log_text", fetch)
    result = await async_search_logs(hass, "zigbee", log_path=str(tmp_path / "home-assistant.log"))
    by_id = {s["id"]: s for s in result["sources"]}
    assert by_id["host"]["matches"] == 1 and by_id["addons/core_mosquitto"]["matches"] == 1
    assert by_id["dns"]["error"]
    host = next(r for r in result["results"] if r["source"] == "host")
    assert "\x1b" not in host["text"] and host["time"]
    assert result["supervisor"] is True and result["total"] == 2
