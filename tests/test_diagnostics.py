"""The diagnostics download carries the raw ?ID reply, without the address."""

from __future__ import annotations

from homeassistant.core import HomeAssistant
from pytest_homeassistant_custom_component.common import MockConfigEntry
from pytest_homeassistant_custom_component.components.diagnostics import (
    get_diagnostics_for_config_entry,
)
from pytest_homeassistant_custom_component.typing import ClientSessionGenerator

from custom_components.panamax_bluebolt.const import DOMAIN

from .fake_pdu import RECORDED_REPLIES, FakePdu


async def test_diagnostics(
    hass: HomeAssistant, hass_client: ClientSessionGenerator, fake_pdu: FakePdu
) -> None:
    entry = MockConfigEntry(
        domain=DOMAIN,
        data={
            "host": "127.0.0.1",
            "port": fake_pdu.port,
            "model": "M4320-PRO",
            "sw_version": "1.010",
        },
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()

    diagnostics = await get_diagnostics_for_config_entry(hass, hass_client, entry)

    replies = diagnostics["replies"]
    assert replies["?ID"] == RECORDED_REPLIES["?ID"]
    assert replies["?LIST_CONFIG"] == RECORDED_REPLIES["?LIST_CONFIG"]
    assert replies["?FAULTSTAT"] == RECORDED_REPLIES["?FAULTSTAT"]
    assert diagnostics["entry_data"]["host"] == "**REDACTED**"
    connection = diagnostics["connection"]
    assert connection["connected"] is True
    assert connection["connected_since"] is not None
    assert connection["reconnects"] == 0
    assert connection["last_error"] is None
    assert diagnostics["state"]["current"] == 1.2
    assert "127.0.0.1" not in str(diagnostics)
