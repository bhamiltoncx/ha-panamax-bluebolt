"""Async Telnet client for Panamax BlueBOLT PDUs."""

from __future__ import annotations

import asyncio
from collections.abc import Callable
import contextlib
import logging
import time
from types import TracebackType
from typing import Self

from .const import (
    COMMAND_INTERVAL,
    CONFIG_QUIET_TIME,
    CONNECT_TIMEOUT,
    FAULT_KEYS,
    NUM_OUTLETS,
    REPLY_TIMEOUT,
    PanamaxIdentity,
    PanamaxState,
    outlet_number,
    parse_identity,
    parse_state,
    split_line,
)

_LOGGER = logging.getLogger(__name__)


class PanamaxConnectionError(Exception):
    """The device could not be reached, or stopped answering."""


class PanamaxTimeoutError(PanamaxConnectionError):
    """The PDU sent nothing for the whole wait; the session may still be fine."""


class PanamaxNotSupportedError(Exception):
    """The device answered ?ID, but not as a Panamax PDU."""


class PanamaxConnection:
    """One Telnet session to a PDU.

    Use it as an async context manager for a short exchange. A long-lived
    owner (the coordinator) calls connect() and close() itself and must close
    it on shutdown.

    Sends are serialized and spaced COMMAND_INTERVAL apart, because the device
    drops commands that arrive faster. Only one task may read at a time.
    """

    def __init__(self, host: str, port: int) -> None:
        self._host = host
        self._port = port
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None
        self._send_lock = asyncio.Lock()
        self._next_send = 0.0
        # The raw reply to each query since connecting, for diagnostics.
        self.replies: dict[str, list[str]] = {}

    @property
    def address(self) -> str:
        return f"{self._host}:{self._port}"

    @property
    def is_connected(self) -> bool:
        return self._writer is not None and not self._writer.is_closing()

    async def connect(self) -> None:
        """Open the Telnet session."""
        try:
            async with asyncio.timeout(CONNECT_TIMEOUT):
                self._reader, self._writer = await asyncio.open_connection(self._host, self._port)
        except (OSError, TimeoutError) as exc:
            raise PanamaxConnectionError(f"Cannot connect to {self.address}: {exc!r}") from exc
        self._next_send = time.monotonic()
        self.replies = {}
        _LOGGER.debug("[%s] Connected", self.address)

    async def __aenter__(self) -> Self:
        await self.connect()
        return self

    async def __aexit__(
        self,
        exc_type: type[BaseException] | None,
        exc: BaseException | None,
        traceback: TracebackType | None,
    ) -> None:
        await self.close()

    async def close(self) -> None:
        """Close the session. Safe to call when already closed."""
        writer = self._writer
        self._reader = None
        self._writer = None
        if writer is None:
            return
        writer.close()
        with contextlib.suppress(OSError):
            await writer.wait_closed()

    async def send(self, command: str) -> None:
        """Send one command without waiting for a reply."""
        async with self._send_lock:
            delay = self._next_send - time.monotonic()
            if delay > 0:
                await asyncio.sleep(delay)
            writer = self._writer
            if writer is None or writer.is_closing():
                raise PanamaxConnectionError(f"Not connected to {self.address}")
            _LOGGER.debug("[%s] Sending %r", self.address, command)
            try:
                writer.write(f"{command}\r\n".encode())
                await writer.drain()
            except OSError as exc:
                raise PanamaxConnectionError(f"Lost connection to {self.address}: {exc!r}") from exc
            finally:
                self._next_send = time.monotonic() + COMMAND_INTERVAL

    async def read_line(self, timeout: float) -> str:
        """Return the next line, without its '\\r\\n'."""
        reader = self._reader
        if reader is None:
            raise PanamaxConnectionError(f"Not connected to {self.address}")
        try:
            async with asyncio.timeout(timeout):
                raw = await reader.readuntil(b"\r\n")
        except TimeoutError as exc:
            raise PanamaxTimeoutError(f"No data from {self.address} for {timeout:.0f} s") from exc
        except (OSError, asyncio.IncompleteReadError) as exc:
            raise PanamaxConnectionError(f"Lost connection to {self.address}: {exc!r}") from exc
        line = raw.decode(errors="replace").strip()
        _LOGGER.debug("[%s] Read %r", self.address, line)
        return line

    async def query(self, command: str, is_complete: Callable[[list[str]], bool]) -> list[str]:
        """Send command and read lines until is_complete(lines) is true.

        Push lines that arrive in the meantime are returned too.
        """
        await self.send(command)
        lines: list[str] = []
        deadline = time.monotonic() + REPLY_TIMEOUT
        while not is_complete(lines):
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise PanamaxConnectionError(
                    f"Incomplete reply to {command} from {self.address}: {lines!r}"
                )
            lines.append(await self.read_line(remaining))
        self.replies[command] = lines
        return lines

    async def read_config(self) -> list[str]:
        """Return the reply to ?LIST_CONFIG, which ends when the PDU goes quiet."""
        await self.send("?LIST_CONFIG")
        lines: list[str] = []
        deadline = time.monotonic() + REPLY_TIMEOUT
        while (remaining := deadline - time.monotonic()) > 0:
            try:
                lines.append(await self.read_line(min(CONFIG_QUIET_TIME, remaining)))
            except PanamaxTimeoutError:
                break  # Quiet: the listing is complete.
        self.replies["?LIST_CONFIG"] = lines
        return lines

    async def identify(self) -> PanamaxIdentity:
        """Ask ?ID. Raises PanamaxNotSupportedError if the reply isn't a Panamax."""
        lines = await self.query(
            "?ID", lambda lines: any(line.upper().startswith("$FIRMWARE") for line in lines)
        )
        identity = parse_identity(lines)
        if identity is None:
            raise PanamaxNotSupportedError(f"{self.address} is not a Panamax PDU: {lines!r}")
        return identity

    async def read_state(self) -> PanamaxState:
        """Query every value the integration tracks."""
        lines: list[str] = []
        lines += await self.query("?OUTLETSTAT", _has_all_outlets)
        lines += await self.query("?VOLTAGE", _has_key("VOLTAGE"))
        lines += await self.query("?CURRENT", _has_key("CURRENT"))
        lines += await self.query("?FAULTSTAT", _has_all_faults)
        return parse_state(lines)


async def probe(host: str, port: int) -> PanamaxIdentity:
    """Connect, identify the device and disconnect."""
    async with PanamaxConnection(host, port) as connection:
        return await connection.identify()


def _keys(lines: list[str]) -> set[str]:
    return {parts[0] for parts in map(split_line, lines) if parts is not None}


def _has_key(key: str) -> Callable[[list[str]], bool]:
    return lambda lines: key in _keys(lines)


def _has_all_outlets(lines: list[str]) -> bool:
    outlets = {outlet_number(key) for key in _keys(lines)}
    return set(range(1, NUM_OUTLETS + 1)) <= outlets


def _has_all_faults(lines: list[str]) -> bool:
    return FAULT_KEYS.keys() <= _keys(lines)
