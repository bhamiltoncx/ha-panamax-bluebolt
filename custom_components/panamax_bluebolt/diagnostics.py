"""Diagnostics for the Panamax BlueBOLT integration.

The download holds the PDU's raw replies from the latest connect (?ID,
?LIST_CONFIG and the state queries), so a report about an untested model has
what's needed to support it, plus the session's history for connection issues.
Telnet replies carry no MAC, serial number or address; the host is redacted.
"""

from __future__ import annotations

from dataclasses import asdict
from typing import Any

from homeassistant.components.diagnostics import REDACTED, async_redact_data
from homeassistant.core import HomeAssistant

from .const import CONF_HOST
from .coordinator import PanamaxConfigEntry

TO_REDACT = {CONF_HOST}


async def async_get_config_entry_diagnostics(
    hass: HomeAssistant, entry: PanamaxConfigEntry
) -> dict[str, Any]:
    coordinator = entry.runtime_data
    error = coordinator.last_exception
    since = coordinator.connected_since
    return {
        "entry_data": async_redact_data(dict(entry.data), TO_REDACT),
        "replies": coordinator.replies,
        "connection": {
            "connected": coordinator.last_update_success,
            "connected_since": None if since is None else since.isoformat(),
            "reconnects": coordinator.reconnects,
            # Errors name the address, which is redacted everywhere else.
            "last_error": (
                None if error is None else str(error).replace(entry.data[CONF_HOST], REDACTED)
            ),
        },
        "state": asdict(coordinator.data),
    }
