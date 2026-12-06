"""A local Telnet server that behaves like a Panamax BlueBOLT PDU.

It answers queries with replies recorded from a real M4320-PRO
(fixtures/m4320_pro_replies.json), applies control commands to its own state,
and pushes changes like the device does once feedback is on. Like the device,
it silently drops a command that arrives less than min_command_gap seconds
after the previous one.
"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
import json
from pathlib import Path
import time

RECORDED_REPLIES: dict[str, list[str]] = {
    key: value
    for key, value in json.loads(
        (Path(__file__).parent / "fixtures" / "m4320_pro_replies.json").read_text()
    ).items()
    if not key.startswith("_")
}


@dataclass
class FakePdu:
    """State and command log of one fake PDU."""

    id_reply: list[str] = field(default_factory=lambda: list(RECORDED_REPLIES["?ID"]))
    outlets: dict[int, bool] = field(default_factory=lambda: dict.fromkeys(range(1, 9), True))
    voltage: int = 123
    current_tenths: int = 12
    min_command_gap: float = 0.9
    received: list[str] = field(default_factory=list)
    dropped: list[str] = field(default_factory=list)
    _server: asyncio.Server | None = None
    _writers: list[asyncio.StreamWriter] = field(default_factory=list)
    _feedback_writers: list[asyncio.StreamWriter] = field(default_factory=list)
    port: int = 0

    async def start(self, port: int = 0) -> None:
        self._server = await asyncio.start_server(self._handle, "127.0.0.1", port)
        self.port = self._server.sockets[0].getsockname()[1]

    async def stop(self) -> None:
        await self.drop_connections()
        if self._server is not None:
            self._server.close()
            await self._server.wait_closed()
            self._server = None

    @property
    def open_connections(self) -> int:
        return sum(1 for writer in self._writers if not writer.is_closing())

    async def drop_connections(self) -> None:
        """Close every session, as the device does after an idle timeout."""
        for writer in self._writers:
            writer.close()
        self._writers.clear()
        self._feedback_writers.clear()

    async def push(self, line: str) -> None:
        """Send an unsolicited line to every session with feedback on."""
        for writer in self._feedback_writers:
            writer.write(f"{line}\r\n".encode())
            await writer.drain()

    async def wait_for_open_connections(self, count: int, timeout: float = 5.0) -> None:
        """Wait until exactly count sessions are open (the server sees closes late)."""
        async with asyncio.timeout(timeout):
            while self.open_connections != count:
                await asyncio.sleep(0.01)

    async def wait_for_command(self, command: str, timeout: float = 5.0) -> None:
        async with asyncio.timeout(timeout):
            while command not in self.received:
                await asyncio.sleep(0.01)

    async def _handle(self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter) -> None:
        self._writers.append(writer)
        last = 0.0
        closed = False
        try:
            while True:
                raw = await reader.readuntil(b"\r\n")
                command = raw.decode().strip()
                now = time.monotonic()
                if now - last < self.min_command_gap:
                    self.dropped.append(command)
                    last = now
                    continue
                last = now
                self.received.append(command)
                for line in await self._apply(command, writer):
                    writer.write(f"{line}\r\n".encode())
                await writer.drain()
        except (asyncio.IncompleteReadError, ConnectionError):
            closed = True
        finally:
            writer.close()
            if closed and writer in self._writers:
                self._writers.remove(writer)

    async def _apply(self, command: str, writer: asyncio.StreamWriter) -> list[str]:
        if command == "?ID":
            return self.id_reply
        if command == "?OUTLETSTAT":
            return [f"$OUTLET{n} = {'ON' if on else 'OFF'}" for n, on in self.outlets.items()]
        if command == "?VOLTAGE":
            return [f"$VOLTAGE = {self.voltage}"]
        if command == "?CURRENT":
            return [f"$CURRENT = {self.current_tenths}"]
        if command in RECORDED_REPLIES:
            if command == "!SET_FEEDBACK ON" and writer not in self._feedback_writers:
                self._feedback_writers.append(writer)
            return RECORDED_REPLIES[command]
        if command.startswith("!SWITCH "):
            _, outlet, state = command.split()
            await self._set_outlets({int(outlet)}, state == "ON")
        elif command in ("!ALL_ON", "!ALL_OFF"):
            await self._set_outlets(set(self.outlets), command == "!ALL_ON")
        return []

    async def _set_outlets(self, outlets: set[int], on: bool) -> None:
        for n in sorted(outlets):
            if self.outlets[n] != on:
                self.outlets[n] = on
                await self.push(f"$OUTLET{n} = {'ON' if on else 'OFF'}")
