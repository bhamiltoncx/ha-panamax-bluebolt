"""PanamaxConnection against the fake PDU, plus opt-in checks against a real one."""

from __future__ import annotations

import pytest

from custom_components.panamax_bluebolt.api import (
    PanamaxConnection,
    PanamaxConnectionError,
    PanamaxNotSupportedError,
    probe,
)
from custom_components.panamax_bluebolt.const import COMMAND_INTERVAL, PanamaxIdentity

from .fake_pdu import RECORDED_REPLIES, FakePdu


async def test_probe_identifies_and_closes(fake_pdu: FakePdu) -> None:
    assert await probe("127.0.0.1", fake_pdu.port) == PanamaxIdentity("M4320-PRO", "1.010")
    await fake_pdu.wait_for_open_connections(0)


async def test_probe_rejects_non_panamax(fake_pdu: FakePdu) -> None:
    fake_pdu.id_reply = ["$OTHERVENDOR", "$BOX", "$FIRMWARE: 9"]
    with pytest.raises(PanamaxNotSupportedError):
        await probe("127.0.0.1", fake_pdu.port)
    await fake_pdu.wait_for_open_connections(0)


async def test_probe_refused(socket_enabled: None) -> None:
    with pytest.raises(PanamaxConnectionError):
        await probe("127.0.0.1", 1)


async def test_sends_are_spaced_so_none_are_dropped(fake_pdu: FakePdu) -> None:
    async with PanamaxConnection("127.0.0.1", fake_pdu.port) as connection:
        for n in (1, 2, 3):
            await connection.send(f"!SWITCH {n} OFF")
        await fake_pdu.wait_for_command("!SWITCH 3 OFF", timeout=COMMAND_INTERVAL * 4)
    assert fake_pdu.dropped == []
    assert fake_pdu.outlets[1] is fake_pdu.outlets[2] is fake_pdu.outlets[3] is False


async def test_read_state_tolerates_a_push_mid_reply(fake_pdu: FakePdu) -> None:
    async with PanamaxConnection("127.0.0.1", fake_pdu.port) as connection:
        await connection.send("!SET_FEEDBACK ON")
        assert await connection.read_line(5) == "$FEEDBACK=ON"
        # Another controller switches outlet 5 off while we read the state.
        fake_pdu.outlets[5] = False
        await fake_pdu.push("$OUTLET5 = OFF")
        state = await connection.read_state()
    assert state.outlets[5] is False
    assert state.voltage == 123 and state.current == 1.2


async def test_read_line_times_out(fake_pdu: FakePdu) -> None:
    async with PanamaxConnection("127.0.0.1", fake_pdu.port) as connection:
        with pytest.raises(PanamaxConnectionError, match="No data"):
            await connection.read_line(0.2)


async def test_read_after_device_closes(fake_pdu: FakePdu) -> None:
    async with PanamaxConnection("127.0.0.1", fake_pdu.port) as connection:
        await fake_pdu.wait_for_open_connections(1)
        await fake_pdu.drop_connections()
        with pytest.raises(PanamaxConnectionError, match="Lost connection"):
            await connection.read_line(5)


async def test_read_config_ends_when_the_pdu_goes_quiet(fake_pdu: FakePdu) -> None:
    async with PanamaxConnection("127.0.0.1", fake_pdu.port) as connection:
        lines = await connection.read_config()
        assert connection.replies["?LIST_CONFIG"] == lines
    assert lines == RECORDED_REPLIES["?LIST_CONFIG"]
