"""Config flow for the Panamax BlueBOLT integration."""

from __future__ import annotations

from typing import Any

from homeassistant.config_entries import ConfigFlow, ConfigFlowResult
from homeassistant.helpers.service_info.dhcp import DhcpServiceInfo

# Home Assistant 2026.10 replaced voluptuous with the API-compatible probatio;
# older releases only have voluptuous.
try:
    import probatio as vol
except ImportError:  # pragma: no cover - Home Assistant before 2026.10
    import voluptuous as vol  # type: ignore[no-redef]

from .api import PanamaxConnectionError, PanamaxNotSupportedError, probe
from .const import (
    CONF_HOST,
    CONF_MODEL,
    CONF_PORT,
    CONF_SW_VERSION,
    DEFAULT_PORT,
    DOMAIN,
    PanamaxIdentity,
)

USER_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_HOST): str,
        vol.Optional(CONF_PORT, default=DEFAULT_PORT): vol.All(
            vol.Coerce(int), vol.Range(min=1, max=65535)
        ),
    }
)


class PanamaxConfigFlow(ConfigFlow, domain=DOMAIN):
    """Set up a Panamax PDU by hand or from DHCP discovery."""

    VERSION = 1

    def __init__(self) -> None:
        self._host = ""
        self._identity: PanamaxIdentity | None = None
        self._title = ""

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        errors: dict[str, str] = {}
        if user_input is not None:
            host: str = user_input[CONF_HOST].strip()
            port: int = user_input[CONF_PORT]
            self._async_abort_entries_match({CONF_HOST: host, CONF_PORT: port})
            try:
                identity = await probe(host, port)
            except PanamaxConnectionError:
                errors["base"] = "cannot_connect"
            except PanamaxNotSupportedError:
                errors["base"] = "not_panamax"
            else:
                # Telnet doesn't reveal the MAC, so a hand-added entry is keyed
                # by address; DHCP discovery checks the host before adding.
                await self.async_set_unique_id(f"{host}:{port}")
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Panamax {identity.model} ({host})",
                    data=_entry_data(host, port, identity),
                )
        return self.async_show_form(
            step_id="user",
            data_schema=USER_SCHEMA,
            errors=errors,
        )

    async def async_step_dhcp(self, discovery_info: DhcpServiceInfo) -> ConfigFlowResult:
        # DHCP gives the MAC as lowercase hex without separators
        # ("1065a3090dc2"); entries created since 1.0 use it as is.
        mac = discovery_info.macaddress
        host = discovery_info.ip
        await self.async_set_unique_id(mac)
        # A known PDU that moved to a new address: follow it.
        self._abort_if_unique_id_configured(updates={CONF_HOST: host})
        # Already added by hand at this address.
        self._async_abort_entries_match({CONF_HOST: host})
        try:
            identity = await probe(host, DEFAULT_PORT)
        except PanamaxConnectionError:
            return self.async_abort(reason="cannot_connect")
        except PanamaxNotSupportedError:
            # Same OUI, but not a Panamax PDU.
            return self.async_abort(reason="not_panamax")
        self._host = host
        self._identity = identity
        # The last three MAC bytes tell several identical PDUs apart.
        self._title = f"Panamax {identity.model} ({mac[6:]})"
        self.context["title_placeholders"] = {"name": self._title}
        return await self.async_step_discovery_confirm()

    async def async_step_discovery_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        assert self._identity is not None
        if user_input is not None:
            return self.async_create_entry(
                title=self._title,
                data=_entry_data(self._host, DEFAULT_PORT, self._identity),
            )
        self._set_confirm_only()
        return self.async_show_form(
            step_id="discovery_confirm",
            description_placeholders={"name": self._title, "host": self._host},
        )


def _entry_data(host: str, port: int, identity: PanamaxIdentity) -> dict[str, Any]:
    return {
        CONF_HOST: host,
        CONF_PORT: port,
        CONF_MODEL: identity.model,
        CONF_SW_VERSION: identity.firmware,
    }
