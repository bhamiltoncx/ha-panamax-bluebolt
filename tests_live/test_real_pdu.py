"""Read-only checks against a real PDU. Sends no control commands.

Run without Home Assistant's test harness, which only allows 127.0.0.1:

    BLUEBOLT_HOST=192.0.2.10 pytest -p no:homeassistant tests_live
"""

from __future__ import annotations

import os

import pytest

from custom_components.panamax_bluebolt.api import PanamaxConnection, probe

HOST = os.environ.get("BLUEBOLT_HOST", "")
PORT = int(os.environ.get("BLUEBOLT_PORT", "23"))

pytestmark = pytest.mark.skipif(not HOST, reason="set BLUEBOLT_HOST to test a real PDU")


async def test_identify() -> None:
    identity = await probe(HOST, PORT)
    assert identity.model
    assert identity.firmware


async def test_read_state() -> None:
    async with PanamaxConnection(HOST, PORT) as connection:
        state = await connection.read_state()
    assert set(state.outlets) == set(range(1, 9))
    assert 90 <= state.voltage <= 140
    assert 0 <= state.current < 20


async def test_read_config() -> None:
    async with PanamaxConnection(HOST, PORT) as connection:
        lines = await connection.read_config()
    assert any(line.startswith("$REBOOT_DELAY") for line in lines)
