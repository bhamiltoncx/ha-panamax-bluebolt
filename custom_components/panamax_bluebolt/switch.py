"""Switch platform for Panamax outlet control."""

from __future__ import annotations

from typing import Any

from homeassistant.components.switch import SwitchEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import NUM_OUTLETS
from .coordinator import PanamaxConfigEntry, PanamaxCoordinator
from .helpers import PanamaxEntity

# Commands are serialized by the connection; state comes back as pushed lines.
PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PanamaxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(PanamaxOutletSwitch(coordinator, n) for n in range(1, NUM_OUTLETS + 1))


class PanamaxOutletSwitch(PanamaxEntity, SwitchEntity):
    """On/off control for one outlet."""

    _attr_translation_key = "outlet"

    def __init__(self, coordinator: PanamaxCoordinator, outlet: int) -> None:
        super().__init__(coordinator, f"outlet_{outlet}")
        self._outlet = outlet
        self._attr_translation_placeholders = {"outlet": str(outlet)}

    @property
    def is_on(self) -> bool | None:
        return self.coordinator.data.outlets.get(self._outlet)

    async def async_turn_on(self, **kwargs: Any) -> None:
        await self.coordinator.async_send_command(f"!SWITCH {self._outlet} ON")

    async def async_turn_off(self, **kwargs: Any) -> None:
        await self.coordinator.async_send_command(f"!SWITCH {self._outlet} OFF")
