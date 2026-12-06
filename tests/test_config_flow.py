"""Config flow tests against the fake PDU."""

from __future__ import annotations

from homeassistant.config_entries import SOURCE_DHCP, SOURCE_USER
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo
from pytest_homeassistant_custom_component.common import MockConfigEntry

from custom_components.panamax_bluebolt.const import DOMAIN

from .fake_pdu import FakePdu

MAC = "1065a3000001"


def _dhcp(host: str = "127.0.0.1") -> DhcpServiceInfo:
    return DhcpServiceInfo(ip=host, hostname="bluebolt", macaddress=MAC)


async def test_user_flow(hass: HomeAssistant, fake_pdu: FakePdu) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    assert result["type"] is FlowResultType.FORM
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "127.0.0.1", "port": fake_pdu.port}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Panamax M4320-PRO (127.0.0.1)"
    assert result["data"] == {
        "host": "127.0.0.1",
        "port": fake_pdu.port,
        "model": "M4320-PRO",
        "sw_version": "1.010",
    }
    assert result["result"].unique_id == f"127.0.0.1:{fake_pdu.port}"


async def test_user_flow_errors_then_recovers(hass: HomeAssistant, fake_pdu: FakePdu) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "127.0.0.1", "port": 1}
    )
    assert result["errors"] == {"base": "cannot_connect"}

    fake_pdu.id_reply = ["$SOMETHING ELSE", "$FIRMWARE: 1"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "127.0.0.1", "port": fake_pdu.port}
    )
    assert result["errors"] == {"base": "not_panamax"}

    fake_pdu.id_reply = ["$PANAMAX", "$M4320-PRO", "$FIRMWARE: 1.010"]
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "127.0.0.1", "port": fake_pdu.port}
    )
    assert result["type"] is FlowResultType.CREATE_ENTRY


async def test_user_flow_already_configured(hass: HomeAssistant, fake_pdu: FakePdu) -> None:
    MockConfigEntry(domain=DOMAIN, data={"host": "127.0.0.1", "port": fake_pdu.port}).add_to_hass(
        hass
    )
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": SOURCE_USER})
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"host": "127.0.0.1", "port": fake_pdu.port}
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"


async def test_dhcp_needs_confirmation(
    hass: HomeAssistant, fake_pdu_on_telnet_port: FakePdu
) -> None:
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_DHCP}, data=_dhcp()
    )
    assert result["type"] is FlowResultType.FORM
    assert result["step_id"] == "discovery_confirm"
    assert hass.config_entries.async_entries(DOMAIN) == []

    result = await hass.config_entries.flow.async_configure(result["flow_id"], {})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Panamax M4320-PRO (000001)"
    assert result["result"].unique_id == MAC
    assert result["data"]["host"] == "127.0.0.1"


async def test_dhcp_ignores_other_devices_with_the_oui(
    hass: HomeAssistant, fake_pdu_on_telnet_port: FakePdu
) -> None:
    fake_pdu_on_telnet_port.id_reply = ["$ANOTHER BRAND", "$FIRMWARE: 3"]
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_DHCP}, data=_dhcp()
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "not_panamax"


async def test_dhcp_updates_moved_device(hass: HomeAssistant) -> None:
    entry = MockConfigEntry(domain=DOMAIN, unique_id=MAC, data={"host": "10.0.0.5", "port": 23})
    entry.add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_DHCP}, data=_dhcp("10.0.0.9")
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
    assert entry.data["host"] == "10.0.0.9"


async def test_dhcp_skips_device_added_by_hand(hass: HomeAssistant) -> None:
    MockConfigEntry(
        domain=DOMAIN, unique_id="10.0.0.5:23", data={"host": "10.0.0.5", "port": 23}
    ).add_to_hass(hass)
    result = await hass.config_entries.flow.async_init(
        DOMAIN, context={"source": SOURCE_DHCP}, data=_dhcp("10.0.0.5")
    )
    assert result["type"] is FlowResultType.ABORT
    assert result["reason"] == "already_configured"
