"""Shared fixtures for the Panamax BlueBOLT tests."""

from __future__ import annotations

from collections.abc import AsyncIterator

import pytest

from .fake_pdu import FakePdu


@pytest.fixture(autouse=True)
def auto_enable_custom_integrations(enable_custom_integrations: None) -> None:
    """Let Home Assistant load custom_components/panamax_bluebolt."""


@pytest.fixture
async def fake_pdu(socket_enabled: None) -> AsyncIterator[FakePdu]:
    """A fake PDU on 127.0.0.1; socket_enabled lifts the harness's socket block."""
    pdu = FakePdu()
    await pdu.start()
    yield pdu
    await pdu.stop()


@pytest.fixture
async def fake_pdu_on_telnet_port(socket_enabled: None) -> AsyncIterator[FakePdu]:
    """A fake PDU on port 23, where DHCP discovery looks.

    Binding below 1024 needs macOS, root, or on Linux
    `sysctl net.ipv4.ip_unprivileged_port_start=0` (the CI workflow sets it).
    """
    pdu = FakePdu()
    try:
        await pdu.start(port=23)
    except PermissionError:
        pytest.skip("cannot bind port 23 here")
    yield pdu
    await pdu.stop()
