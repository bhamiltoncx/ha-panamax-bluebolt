"""Coordinator holding one persistent feedback session per PDU."""

from __future__ import annotations

import asyncio
from datetime import datetime
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed
from homeassistant.util import dt as dt_util

from .api import PanamaxConnection, PanamaxConnectionError
from .const import (
    CONF_HOST,
    CONF_PORT,
    DEFAULT_PORT,
    DOMAIN,
    IDLE_TIMEOUT,
    POLL_INTERVAL,
    RECONNECT_INITIAL,
    RECONNECT_MAX,
    PanamaxState,
    apply_feedback_line,
)

_LOGGER = logging.getLogger(__name__)

type PanamaxConfigEntry = ConfigEntry[PanamaxCoordinator]


class PanamaxCoordinator(DataUpdateCoordinator[PanamaxState]):
    """Keeps a Telnet session open with feedback on, so the PDU pushes changes.

    Outlet and fault changes are pushed. Voltage and current are not, so they
    are polled every POLL_INTERVAL; their replies come back on the same session.
    """

    config_entry: PanamaxConfigEntry

    def __init__(self, hass: HomeAssistant, entry: PanamaxConfigEntry) -> None:
        host: str = entry.data[CONF_HOST]
        port = int(entry.data.get(CONF_PORT, DEFAULT_PORT))
        super().__init__(
            hass,
            _LOGGER,
            config_entry=entry,
            name=f"{DOMAIN} {host}:{port}",
            update_interval=None,
        )
        self._connection = PanamaxConnection(host, port)
        # For diagnostics.
        self.connected_since: datetime | None = None
        self.reconnects = 0

    async def _async_update_data(self) -> PanamaxState:
        """Open the session. Called only by the first refresh."""
        try:
            return await self._connect()
        except PanamaxConnectionError as exc:
            await self._connection.close()
            raise UpdateFailed(str(exc)) from exc

    async def _connect(self) -> PanamaxState:
        await self._connection.close()
        await self._connection.connect()
        await self._connection.identify()
        # Before read_state, so any push swallowed by the listing is superseded.
        await self._connection.read_config()
        state = await self._connection.read_state()
        await self._connection.send("!SET_FEEDBACK ON")
        self.connected_since = dt_util.utcnow()
        return state

    def start(self) -> None:
        """Start the listener and poller; the entry cancels them on unload."""
        self.config_entry.async_create_background_task(
            self.hass, self._run_listener(), f"{self.name} listener"
        )
        self.config_entry.async_create_background_task(
            self.hass, self._run_poller(), f"{self.name} poller"
        )

    async def _run_listener(self) -> None:
        """Apply each line the PDU sends; reconnect when the session dies."""
        backoff = RECONNECT_INITIAL
        while True:
            try:
                line = await self._connection.read_line(IDLE_TIMEOUT)
            except PanamaxConnectionError as exc:
                # Marks every entity unavailable and logs once.
                self.async_set_update_error(exc)
                await self._connection.close()
                await asyncio.sleep(backoff)
                try:
                    state = await self._connect()
                except PanamaxConnectionError as reconnect_exc:
                    _LOGGER.debug("Reconnect to %s failed: %s", self.name, reconnect_exc)
                    backoff = min(backoff * 2, RECONNECT_MAX)
                    continue
                backoff = RECONNECT_INITIAL
                self.reconnects += 1
                _LOGGER.info("Reconnected to %s", self.name)
                self.async_set_updated_data(state)
                continue
            new_state = apply_feedback_line(self.data, line)
            if new_state is not None and new_state != self.data:
                self.async_set_updated_data(new_state)

    async def _run_poller(self) -> None:
        while True:
            await asyncio.sleep(POLL_INTERVAL)
            try:
                await self._connection.send("?VOLTAGE")
                await self._connection.send("?CURRENT")
            except PanamaxConnectionError:
                pass  # The listener notices and reconnects.

    @property
    def replies(self) -> dict[str, list[str]]:
        """The PDU's raw reply to each query since the latest connect."""
        return self._connection.replies

    async def async_send_command(self, command: str) -> None:
        """Send a control command; its effect comes back as a pushed line."""
        try:
            await self._connection.send(command)
        except PanamaxConnectionError as exc:
            raise HomeAssistantError(
                translation_domain=DOMAIN,
                translation_key="command_failed",
                translation_placeholders={"command": command, "error": str(exc)},
            ) from exc

    async def async_shutdown(self) -> None:
        await super().async_shutdown()
        await self._connection.close()
