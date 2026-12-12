"""Optional access to Supervisor/Host/add-on logs on HAOS and Supervised installs.

Home Assistant Core cannot read Supervisor, Host, or add-on logs as plain
files the way it can read its own `home-assistant.log` - those only exist
inside separate containers/journald and are reachable only through the
Supervisor's API. This is the same set of sources shown in the dropdown on
Settings -> System -> Logs.

The Supervisor is reached through Home Assistant's own connection to it,
from its Supervisor integration (hassio): over the Supervisor's Unix socket
on current releases, where the Supervisor knows who's calling from the
socket itself. Log Doctor never uses the SUPERVISOR_TOKEN itself - calling
the Supervisor with it is deprecated (a Repairs issue says so). The
connection helper is internal to Home Assistant, so it's looked up
defensively: if it's missing or has changed, or the Supervisor integration
isn't set up (Home Assistant Container/Core), `supervisor_available()` is
False and the Supervisor logs are simply skipped - with a note in the
scan's sources (see `supervisor_unavailable_reason()`) when this looks like
a Supervisor install.
"""
from __future__ import annotations

import asyncio
import logging
import os
from typing import Any

import aiohttp

from homeassistant.core import HomeAssistant

from .const import SUPERVISOR_LOG_LINES

_LOGGER = logging.getLogger(__name__)

_HASSIO = "hassio"

# Fixed Supervisor-managed log sources, matching the dropdown on
# Settings -> System -> Logs. "core" is deliberately excluded - Log Doctor
# already reads the full home-assistant.log file directly, which is a more
# complete history than the bounded tail this endpoint returns.
_SYSTEM_SOURCES = [
    ("supervisor/logs", "Supervisor"),
    ("host/logs", "Host"),
    ("dns/logs", "DNS"),
    ("audio/logs", "Audio"),
    ("cli/logs", "CLI"),
    ("multicast/logs", "Multicast"),
]


def _connection(hass: HomeAssistant) -> Any | None:
    """Home Assistant's connection to the Supervisor, or None.

    hassio's get_supervisor_connection(): a session, the base URL and the
    headers to send (none over the Unix socket).
    """
    if _HASSIO not in hass.config.components:
        return None
    try:
        from homeassistant.components.hassio.handler import (  # noqa: PLC0415
            get_supervisor_connection,
        )

        connection = get_supervisor_connection(hass)
        # What's used below, checked up front.
        connection.session, connection.base_url, connection.auth_headers  # noqa: B018
    except Exception:  # noqa: BLE001 - an internal API; without it, no Supervisor logs
        _LOGGER.debug("Home Assistant's connection to the Supervisor isn't available", exc_info=True)
        return None
    return connection


def supervisor_available(hass: HomeAssistant) -> bool:
    """True when the Supervisor's logs can be read (HAOS/Supervised)."""
    return _connection(hass) is not None


def supervisor_unavailable_reason(hass: HomeAssistant) -> str | None:
    """Why a Supervisor install's logs can't be read, or None.

    None too when there's no Supervisor at all (Home Assistant
    Container/Core), where there are no such logs to read.
    """
    if supervisor_available(hass):
        return None
    if _HASSIO not in hass.config.components and not os.environ.get("SUPERVISOR"):
        return None
    if _HASSIO not in hass.config.components:
        return "Home Assistant's Supervisor integration isn't set up"
    return "Couldn't use Home Assistant's connection to the Supervisor (it may have changed in this release)"


async def _async_get(
    hass: HomeAssistant, path: str, *, params: dict[str, Any] | None = None, timeout: float = 30
) -> aiohttp.ClientResponse | None:
    connection = _connection(hass)
    if connection is None:
        return None
    url = connection.base_url.with_path(f"/{path}")
    if url.raw_path != f"/{path}":  # e.g. ".." in an add-on slug
        return None
    return await connection.session.get(
        url,
        headers=dict(connection.auth_headers),
        params=params,
        timeout=aiohttp.ClientTimeout(total=timeout),
    )


async def async_fetch_log_text(
    hass: HomeAssistant, log_path: str, max_lines: int = SUPERVISOR_LOG_LINES
) -> str | None:
    """Fetch plain-text logs for one Supervisor-managed source, e.g. 'host/logs'.

    Supervisor's /logs endpoints default to only the last 100 lines unless a
    "lines" query parameter is passed - without it, Log Doctor would silently
    miss anything older than that tiny tail.

    "verbose" asks for journal lines with the time each was logged (in UTC)
    in front, as the Host log always has; without it add-on, Supervisor and
    plugin logs come as bare messages, which every scan would count again
    at its own time.
    """
    try:
        resp = await _async_get(hass, log_path, params={"lines": max_lines, "verbose": ""})
        if resp is None:
            return None
        async with resp:
            if resp.status not in (200, 206):
                _LOGGER.debug("Log fetch for %s returned HTTP %s", log_path, resp.status)
                return None
            return await resp.text(errors="replace")
    except (aiohttp.ClientError, TimeoutError) as err:
        _LOGGER.debug("Could not fetch logs for %s: %s", log_path, err)
        return None


async def async_list_addon_sources(hass: HomeAssistant) -> list[tuple[str, str]]:
    """Return (log_path, display_name) for every installed add-on."""
    try:
        resp = await _async_get(hass, "addons", timeout=10)
        if resp is None:
            return []
        async with resp:
            if resp.status != 200:
                return []
            payload = await resp.json()
    except (aiohttp.ClientError, TimeoutError, ValueError) as err:
        _LOGGER.debug("Could not list add-ons: %s", err)
        return []

    addons = (payload.get("data") or {}).get("addons") or []
    return [
        (f"addons/{addon['slug']}/logs", addon.get("name") or addon["slug"])
        for addon in addons
        if addon.get("slug")
    ]


async def async_list_all_sources(hass: HomeAssistant) -> list[tuple[str, str]]:
    """Every Supervisor-managed log source Log Doctor should check: system + add-ons."""
    if not supervisor_available(hass):
        return []
    addon_sources = await async_list_addon_sources(hass)
    return _SYSTEM_SOURCES + addon_sources


async def async_fetch_all_logs(
    hass: HomeAssistant, sources: list[tuple[str, str]]
) -> dict[str, tuple[str, str | None]]:
    """Fetch all given sources concurrently.

    Returns {log_path: (display_name, text_or_None)}.
    """
    if not sources:
        return {}
    texts = await asyncio.gather(
        *(async_fetch_log_text(hass, path) for path, _name in sources)
    )
    return {
        path: (name, text) for (path, name), text in zip(sources, texts, strict=True)
    }
