"""Reaching the Supervisor's logs through Home Assistant's own connection."""
from __future__ import annotations

import sys
from types import ModuleType, SimpleNamespace

import aiohttp
from aiohttp import web
from yarl import URL

from custom_components.log_doctor import hassio_client

_HANDLER = "homeassistant.components.hassio.handler"


async def _supervisor(seen):
    """A stand-in Supervisor on localhost; returns (runner, base URL)."""

    async def logs(request):
        seen.append((request.path, dict(request.query), request.headers.get("Authorization")))
        return web.Response(text=f"2026-12-12 08:00:00.000+00:00 homeassistant {request.match_info['src']}[1]: hello\n", status=206)

    async def addons(request):
        seen.append((request.path, dict(request.query), request.headers.get("Authorization")))
        return web.json_response({"result": "ok", "data": {"addons": [{"slug": "core_mosquitto", "name": "Mosquitto broker"}, {"name": "no slug"}]}})

    app = web.Application()
    app.router.add_get("/addons", addons)
    app.router.add_get("/addons/{slug}/logs", lambda r: logs_with(r, logs))
    app.router.add_get("/{src}/logs", logs)
    runner = web.AppRunner(app)
    await runner.setup()
    site = web.TCPSite(runner, "127.0.0.1", 0)
    await site.start()
    port = site._server.sockets[0].getsockname()[1]
    return runner, URL(f"http://127.0.0.1:{port}")


async def logs_with(request, logs):
    request.match_info["src"] = request.match_info["slug"]
    return await logs(request)


def _handler_module(monkeypatch, connection=None, broken=False):
    module = ModuleType(_HANDLER)
    if not broken:
        module.get_supervisor_connection = lambda hass: connection
    monkeypatch.setitem(sys.modules, _HANDLER, module)


async def test_not_a_supervisor_install(hass, monkeypatch):
    monkeypatch.delenv("SUPERVISOR", raising=False)
    assert hassio_client.supervisor_available(hass) is False
    assert hassio_client.supervisor_unavailable_reason(hass) is None
    assert await hassio_client.async_list_all_sources(hass) == []
    assert await hassio_client.async_fetch_log_text(hass, "host/logs") is None
    # A Supervisor install without the Supervisor integration set up.
    monkeypatch.setenv("SUPERVISOR", "172.30.32.2")
    assert "isn't set up" in hassio_client.supervisor_unavailable_reason(hass)


async def test_connection_helper_missing(hass, monkeypatch):
    hass.config.components.add("hassio")
    _handler_module(monkeypatch, broken=True)  # e.g. an older Home Assistant
    assert hassio_client.supervisor_available(hass) is False
    assert "connection to the Supervisor" in hassio_client.supervisor_unavailable_reason(hass)


async def test_logs_through_home_assistants_connection(hass, monkeypatch):
    monkeypatch.setenv("SUPERVISOR_TOKEN", "must-not-be-sent")
    seen = []
    runner, base = await _supervisor(seen)
    session = aiohttp.ClientSession()
    try:
        hass.config.components.add("hassio")
        # Over the Unix socket there are no auth headers at all.
        _handler_module(monkeypatch, SimpleNamespace(session=session, base_url=base, auth_headers={}))
        assert hassio_client.supervisor_available(hass)
        assert hassio_client.supervisor_unavailable_reason(hass) is None
        sources = await hassio_client.async_list_all_sources(hass)
        assert ("addons/core_mosquitto/logs", "Mosquitto broker") in sources
        assert ("host/logs", "Host") in sources and len(sources) == 7
        fetched = await hassio_client.async_fetch_all_logs(hass, [("host/logs", "Host"), ("addons/core_mosquitto/logs", "Mosquitto broker")])
        assert "host[1]: hello" in fetched["host/logs"][1]
        assert "core_mosquitto[1]: hello" in fetched["addons/core_mosquitto/logs"][1]
        assert ("/host/logs", {"lines": "1000", "verbose": ""}, None) in seen
        assert all(auth is None for _path, _query, auth in seen)
        # A path that would leave the API isn't requested.
        assert await hassio_client.async_fetch_log_text(hass, "addons/../../etc/logs") is None
    finally:
        await session.close()
        await runner.cleanup()
