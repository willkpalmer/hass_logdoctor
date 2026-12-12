"""WebSocket commands for the Log Doctor panel's Settings view.

Everything the integration's Configure dialog and its entities offer, on
one page:

- log_doctor/settings/get - current settings, the choices some of them
  need (Mobile App devices, notify services), and the last scan's status
- log_doctor/settings/update - save settings; validated with the same
  schema as the Configure dialog, then stored as the entry's options, which
  reloads the integration just as saving that dialog does
- log_doctor/settings/set_auto_investigate - the Auto-investigate switch
- log_doctor/settings/scan_now - the Scan now button
- log_doctor/settings/clear_history - the log_doctor.clear_history service
- log_doctor/settings/status - just the last scan's status, for the
  panel's header

and for the panel's Insights page:

- log_doctor/insights/get - warnings and errors over time (stats.py), for
  the last 24 hours, 7 days or 30 days, and a preview of the weekly digest
  (weekly_digest.py), noisiest integrations included
- log_doctor/insights/send_digest - send the weekly digest now

and for the panel's Search page:

- log_doctor/search - search every log for some text (log_search.py)

The OpenAI API key is never sent to the browser: the page only learns
whether one is set, and sends a new key (or a request to remove it) only
when the user changes it.
"""
from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components import websocket_api
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er

from .config_flow import _build_schema, validate_schedule
from .const import (
    CONF_LOG_PATH,
    RUNNING_VERSION,
    installed_version,
    CONF_WEEKLY_DIGEST,
    CONF_WEEKLY_DIGEST_DAY,
    DATA_STATS,
    DEFAULT_WEEKLY_DIGEST,
    DEFAULT_WEEKLY_DIGEST_DAY,
    WEEKDAYS,
    CONF_AUTOMATION_FAILURE_NOTIFY_DEVICE,
    CONF_OPENAI_API_KEY,
    DOMAIN,
    SEVERITY_LEVELS,
)
from .log_search import SearchError, async_search_logs
from .paths import failure_log_path, reviews_dir
from .weekly_digest import async_build_digest

_SCHEDULE_ERRORS = {
    "scan_time": "Scan times: use HH:MM, separated by commas, e.g. 08:00, 20:00",
    "scan_interval": "Scan every: at least every 5 minutes, at most once a week",
}

WS_GET = "log_doctor/settings/get"
WS_UPDATE = "log_doctor/settings/update"
WS_SET_AUTO_INVESTIGATE = "log_doctor/settings/set_auto_investigate"
WS_SCAN_NOW = "log_doctor/settings/scan_now"
WS_CLEAR_HISTORY = "log_doctor/settings/clear_history"
WS_STATUS = "log_doctor/settings/status"
WS_INSIGHTS = "log_doctor/insights/get"
WS_SEND_DIGEST = "log_doctor/insights/send_digest"
WS_SEARCH = "log_doctor/search"

# Insights ranges: (points, one per hour or day).
_RANGES = {"24h": (24, "hour"), "7d": (7 * 24, "hour"), "30d": (30, "day")}


@callback
def async_setup(hass: HomeAssistant) -> None:
    websocket_api.async_register_command(hass, websocket_get)
    websocket_api.async_register_command(hass, websocket_update)
    websocket_api.async_register_command(hass, websocket_set_auto_investigate)
    websocket_api.async_register_command(hass, websocket_scan_now)
    websocket_api.async_register_command(hass, websocket_clear_history)
    websocket_api.async_register_command(hass, websocket_status)
    websocket_api.async_register_command(hass, websocket_insights)
    websocket_api.async_register_command(hass, websocket_send_digest)
    websocket_api.async_register_command(hass, websocket_search)


def _entry(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg_id: int
) -> ConfigEntry | None:
    entries = hass.config_entries.async_entries(DOMAIN)
    if not entries:
        connection.send_error(msg_id, "not_loaded", "WP Log Doctor isn't set up")
        return None
    return entries[0]


def _coordinator(hass: HomeAssistant, entry: ConfigEntry) -> Any:
    return hass.data.get(DOMAIN, {}).get(entry.entry_id)


def _current_options(entry: ConfigEntry) -> dict[str, Any]:
    return {**entry.data, **entry.options}


def _mobile_devices(hass: HomeAssistant) -> list[dict[str, str]]:
    registry = dr.async_get(hass)
    devices = []
    for mobile_entry in hass.config_entries.async_entries("mobile_app"):
        for device in dr.async_entries_for_config_entry(registry, mobile_entry.entry_id):
            devices.append({"id": device.id, "name": device.name_by_user or device.name or device.id})
    return sorted(devices, key=lambda d: d["name"].lower())


def _status(hass: HomeAssistant, entry: ConfigEntry) -> dict[str, Any]:
    coordinator = _coordinator(hass, entry)
    status: dict[str, Any] = {
        "loaded": coordinator is not None,
        "reviews_dir": str(reviews_dir(hass)),
        "failure_log": str(failure_log_path(hass)),
    }
    if coordinator is None:
        return status
    last_scan = coordinator.store.data.last_scan
    status["last_scan"] = last_scan.isoformat() if last_scan else None
    summary = coordinator.store.data.last_summary
    status["summary"] = summary
    if summary:
        status["anomalies"] = summary.get("anomalies")
        status["new"] = summary.get("new")
        status["report_file"] = summary.get("report_file")
    status["auto_investigate"] = coordinator.store.data.auto_investigate
    status["openai_configured"] = bool(coordinator.openai_api_key)
    status["last_scan_ok"] = coordinator.last_update_success
    if coordinator.last_exception is not None and not coordinator.last_update_success:
        status["last_error"] = str(coordinator.last_exception)
    return status


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): WS_GET})
@callback
def websocket_get(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (entry := _entry(hass, connection, msg["id"])) is None:
        return
    options = _current_options(entry)
    # Settings added in later versions aren't stored on older installs yet;
    # show their defaults, as the Configure dialog would.
    for key in _build_schema(hass, options).schema:
        if key not in options and key.default is not vol.UNDEFINED:
            options[str(key)] = key.default()
    api_key_set = bool(options.pop(CONF_OPENAI_API_KEY, None))
    connection.send_result(
        msg["id"],
        {
            "options": options,
            "openai_api_key_set": api_key_set,
            "severity_levels": SEVERITY_LEVELS,
            "weekdays": WEEKDAYS,
            "default_log_path": hass.config.path("home-assistant.log"),
            "mobile_devices": _mobile_devices(hass),
            "notify_services": sorted(hass.services.async_services().get("notify", {})),
            "status": _status(hass, entry),
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_UPDATE,
        vol.Required("options"): dict,
        vol.Optional("clear_openai_api_key", default=False): bool,
    }
)
@callback
def websocket_update(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (entry := _entry(hass, connection, msg["id"])) is None:
        return
    current = _current_options(entry)
    new = {**current, **msg["options"]}
    if msg["clear_openai_api_key"]:
        new[CONF_OPENAI_API_KEY] = ""
    # An optional device picked as "none" is left out, as the Configure
    # dialog does, then stored as explicitly empty (see config_flow.py).
    device = new.pop(CONF_AUTOMATION_FAILURE_NOTIFY_DEVICE, None) or None
    if device is not None:
        new[CONF_AUTOMATION_FAILURE_NOTIFY_DEVICE] = device
    schema = _build_schema(hass, current)
    # Settings removed in later versions (e.g. battery_threshold before
    # 0.23.0) may still be stored; drop them rather than fail validation.
    known = {str(key) for key in schema.schema}
    new = {key: value for key, value in new.items() if key in known}
    try:
        validated = schema(new)
    except vol.Invalid as err:
        path = " → ".join(str(p) for p in err.path) if err.path else ""
        connection.send_error(
            msg["id"], "invalid_format", f"{path}: {err.msg}" if path else str(err)
        )
        return
    # The scan schedule, which the schema's selectors can't check.
    try:
        scan_interval_check = validate_schedule(validated)
    except Exception:  # noqa: BLE001
        scan_interval_check = {"scan_time": "invalid_scan_time"}
    if scan_interval_check:
        field, _code = next(iter(scan_interval_check.items()))
        connection.send_error(msg["id"], "invalid_format", _SCHEDULE_ERRORS.get(field, field))
        return
    validated.setdefault(CONF_AUTOMATION_FAILURE_NOTIFY_DEVICE, None)
    changed = validated != current
    if changed:
        # Same as saving the Configure dialog: stored as options, and the
        # entry's update listener reloads the integration.
        hass.config_entries.async_update_entry(entry, options=validated)
    connection.send_result(msg["id"], {"changed": changed})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): WS_SET_AUTO_INVESTIGATE, vol.Required("enabled"): bool}
)
@websocket_api.async_response
async def websocket_set_auto_investigate(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (entry := _entry(hass, connection, msg["id"])) is None:
        return
    # Go through the switch entity when it exists, so its state (and
    # anything automating on it) stays in step with the page.
    entity_id = er.async_get(hass).async_get_entity_id(
        "switch", DOMAIN, f"{entry.entry_id}_auto_investigate"
    )
    if entity_id and hass.states.get(entity_id) is not None:
        await hass.services.async_call(
            "switch",
            "turn_on" if msg["enabled"] else "turn_off",
            {"entity_id": entity_id},
            blocking=True,
            context=connection.context(msg),
        )
    elif (coordinator := _coordinator(hass, entry)) is not None:
        coordinator.store.data.auto_investigate = msg["enabled"]
        await coordinator.store.async_save()
    else:
        connection.send_error(msg["id"], "not_loaded", "WP Log Doctor isn't loaded")
        return
    connection.send_result(msg["id"], {"enabled": msg["enabled"]})


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): WS_SCAN_NOW})
@websocket_api.async_response
async def websocket_scan_now(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (entry := _entry(hass, connection, msg["id"])) is None:
        return
    if (coordinator := _coordinator(hass, entry)) is None:
        connection.send_error(msg["id"], "not_loaded", "WP Log Doctor isn't loaded")
        return
    await coordinator.async_refresh()
    connection.send_result(msg["id"], {"status": _status(hass, entry)})


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): WS_CLEAR_HISTORY})
@websocket_api.async_response
async def websocket_clear_history(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (entry := _entry(hass, connection, msg["id"])) is None:
        return
    if (coordinator := _coordinator(hass, entry)) is None:
        connection.send_error(msg["id"], "not_loaded", "WP Log Doctor isn't loaded")
        return
    await coordinator.store.async_clear_history()
    connection.send_result(msg["id"])


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): WS_STATUS})
@websocket_api.async_response
async def websocket_status(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (entry := _entry(hass, connection, msg["id"])) is None:
        return
    status = _status(hass, entry)
    # Updated but not restarted yet: the panel says so.
    status["running_version"] = RUNNING_VERSION
    status["installed_version"] = await hass.async_add_executor_job(installed_version)
    connection.send_result(msg["id"], {"status": status})


@websocket_api.require_admin
@websocket_api.websocket_command(
    {vol.Required("type"): WS_INSIGHTS, vol.Optional("range", default="7d"): vol.In(list(_RANGES))}
)
@websocket_api.async_response
async def websocket_insights(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (entry := _entry(hass, connection, msg["id"])) is None:
        return
    stats = hass.data.get(DATA_STATS)
    points, bucket = _RANGES[msg["range"]]
    series: list[dict[str, Any]] = []
    if stats is not None:
        series = stats.hourly(points) if bucket == "hour" else stats.daily(points)
    digest = await async_build_digest(hass)
    options = _current_options(entry)
    coordinator = _coordinator(hass, entry)
    connection.send_result(
        msg["id"],
        {
            "range": msg["range"],
            "bucket": bucket,
            "series": series,
            "digest": {"title": digest.title, "markdown": digest.markdown, "data": digest.data},
            "weekly": {
                "enabled": options.get(CONF_WEEKLY_DIGEST, DEFAULT_WEEKLY_DIGEST),
                "day": options.get(CONF_WEEKLY_DIGEST_DAY, DEFAULT_WEEKLY_DIGEST_DAY),
                "days": WEEKDAYS,
                "last_sent": coordinator.store.data.last_digest if coordinator else None,
            },
        },
    )


@websocket_api.require_admin
@websocket_api.websocket_command({vol.Required("type"): WS_SEND_DIGEST})
@websocket_api.async_response
async def websocket_send_digest(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (entry := _entry(hass, connection, msg["id"])) is None:
        return
    if (coordinator := _coordinator(hass, entry)) is None:
        connection.send_error(msg["id"], "not_loaded", "WP Log Doctor isn't loaded")
        return
    digest = await coordinator.async_send_weekly_digest()
    connection.send_result(
        msg["id"], {"title": digest.title, "last_sent": coordinator.store.data.last_digest}
    )


@websocket_api.require_admin
@websocket_api.websocket_command(
    {
        vol.Required("type"): WS_SEARCH,
        vol.Required("query"): vol.All(str, vol.Length(min=1, max=500)),
        vol.Optional("case_sensitive", default=False): bool,
        vol.Optional("regex", default=False): bool,
    }
)
@websocket_api.async_response
async def websocket_search(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    if (entry := _entry(hass, connection, msg["id"])) is None:
        return
    coordinator = _coordinator(hass, entry)
    log_path = (
        coordinator.log_path
        if coordinator is not None
        else _current_options(entry).get(CONF_LOG_PATH) or hass.config.path("home-assistant.log")
    )
    try:
        result = await async_search_logs(
            hass,
            msg["query"],
            log_path=log_path,
            case_sensitive=msg["case_sensitive"],
            regex=msg["regex"],
        )
    except SearchError as err:
        connection.send_error(msg["id"], "invalid_query", str(err))
        return
    connection.send_result(msg["id"], result)
