"""Setup, push updates, commands, reconnects and unload against the fake PDU."""

from __future__ import annotations

import asyncio
from collections.abc import Callable

from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import STATE_OFF, STATE_ON, STATE_UNAVAILABLE
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers import entity_registry as er
import pytest
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.panamax_bluebolt.const import DOMAIN, RECONNECT_INITIAL

from .fake_pdu import FakePdu


def _entity_id(hass: HomeAssistant, entry: MockConfigEntry, platform: str, key: str) -> str:
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, f"{entry.entry_id}_{key}")
    assert entity_id is not None, key
    return entity_id


async def _wait_for(check: Callable[[], bool], timeout: float = 5.0) -> None:
    async with asyncio.timeout(timeout):
        while not check():
            await asyncio.sleep(0.02)


@pytest.fixture
async def entry(hass: HomeAssistant, fake_pdu: FakePdu) -> MockConfigEntry:
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Panamax M4320-PRO (test)",
        unique_id="1065a3000001",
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
    return entry


async def test_setup_reads_state(
    hass: HomeAssistant, entry: MockConfigEntry, fake_pdu: FakePdu
) -> None:
    assert entry.state is ConfigEntryState.LOADED
    assert hass.states.get(_entity_id(hass, entry, "switch", "outlet_1")).state == STATE_ON
    assert hass.states.get(_entity_id(hass, entry, "sensor", "voltage")).state == "123"
    assert hass.states.get(_entity_id(hass, entry, "sensor", "current")).state == "1.2"
    assert hass.states.get(_entity_id(hass, entry, "sensor", "apparent_power")).state == "147.6"
    assert hass.states.get(_entity_id(hass, entry, "sensor", "estimated_power")).state == "95.9"
    assert (
        hass.states.get(_entity_id(hass, entry, "binary_sensor", "fault_power")).state == STATE_OFF
    )
    assert "!SET_FEEDBACK ON" in fake_pdu.received
    assert fake_pdu.dropped == []


async def test_pushed_changes_update_entities(
    hass: HomeAssistant, entry: MockConfigEntry, fake_pdu: FakePdu
) -> None:
    outlet_6 = _entity_id(hass, entry, "switch", "outlet_6")
    power_fault = _entity_id(hass, entry, "binary_sensor", "fault_power")
    await fake_pdu.push("$OUTLET6 = OFF")
    await fake_pdu.push("$PWR =UNDERVOLTAGE")
    await _wait_for(lambda: hass.states.get(power_fault).state == STATE_ON)
    assert hass.states.get(outlet_6).state == STATE_OFF


async def test_switch_round_trip(
    hass: HomeAssistant, entry: MockConfigEntry, fake_pdu: FakePdu
) -> None:
    outlet_2 = _entity_id(hass, entry, "switch", "outlet_2")
    outlet_3 = _entity_id(hass, entry, "switch", "outlet_3")
    # Two outlets at once: the device would drop the second if sent back to back.
    await hass.services.async_call(
        "switch", "turn_off", {"entity_id": [outlet_2, outlet_3]}, blocking=True
    )
    # The service returns once both commands are sent; each state arrives as
    # a pushed line afterwards.
    await _wait_for(
        lambda: hass.states.get(outlet_2).state == hass.states.get(outlet_3).state == STATE_OFF
    )
    assert fake_pdu.dropped == []


async def test_cycle_button(hass: HomeAssistant, entry: MockConfigEntry, fake_pdu: FakePdu) -> None:
    await hass.services.async_call(
        "button",
        "press",
        {"entity_id": _entity_id(hass, entry, "button", "cycle_8")},
        blocking=True,
    )
    await fake_pdu.wait_for_command("#CYCLE 8:30")


async def test_unavailable_then_reconnects(
    hass: HomeAssistant, entry: MockConfigEntry, fake_pdu: FakePdu
) -> None:
    outlet_1 = _entity_id(hass, entry, "switch", "outlet_1")
    await fake_pdu.drop_connections()
    await _wait_for(lambda: hass.states.get(outlet_1).state == STATE_UNAVAILABLE)

    # Home Assistant skips unavailable entities in service calls; a command
    # sent before the listener notices the drop must still fail loudly.
    with pytest.raises(HomeAssistantError, match="Could not send"):
        await entry.runtime_data.async_send_command("!ALL_OFF")

    # Meanwhile outlet 4 was switched off at the device.
    fake_pdu.outlets[4] = False
    await _wait_for(
        lambda: hass.states.get(outlet_1).state == STATE_ON, timeout=RECONNECT_INITIAL + 10
    )
    assert hass.states.get(_entity_id(hass, entry, "switch", "outlet_4")).state == STATE_OFF
    assert fake_pdu.open_connections == 1
    assert entry.runtime_data.reconnects == 1


async def test_unload_closes_the_session(
    hass: HomeAssistant, entry: MockConfigEntry, fake_pdu: FakePdu
) -> None:
    await fake_pdu.wait_for_open_connections(1)
    assert await hass.config_entries.async_unload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.NOT_LOADED
    await fake_pdu.wait_for_open_connections(0)


async def test_setup_retries_when_unreachable(hass: HomeAssistant, socket_enabled: None) -> None:
    entry = MockConfigEntry(domain=DOMAIN, data={"host": "127.0.0.1", "port": 1})
    entry.add_to_hass(hass)
    assert not await hass.config_entries.async_setup(entry.entry_id)
    assert entry.state is ConfigEntryState.SETUP_RETRY
