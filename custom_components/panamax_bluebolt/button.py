"""Button platform for Panamax bulk and cycle controls."""

from __future__ import annotations

from homeassistant.components.button import ButtonEntity
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import CYCLE_OFF_SECONDS, NUM_OUTLETS
from .coordinator import PanamaxConfigEntry, PanamaxCoordinator
from .helpers import PanamaxEntity

PARALLEL_UPDATES = 0


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PanamaxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    entities: list[ButtonEntity] = [
        PanamaxCommandButton(coordinator, "all_on", "!ALL_ON"),
        PanamaxCommandButton(coordinator, "all_off", "!ALL_OFF"),
    ]
    entities.extend(PanamaxCycleButton(coordinator, n) for n in range(1, NUM_OUTLETS + 1))
    async_add_entities(entities)


class PanamaxCommandButton(PanamaxEntity, ButtonEntity):
    """Sends one fixed command, e.g. !ALL_ON."""

    def __init__(self, coordinator: PanamaxCoordinator, key: str, command: str) -> None:
        super().__init__(coordinator, key)
        self._attr_translation_key = key
        self._command = command

    async def async_press(self) -> None:
        await self.coordinator.async_send_command(self._command)


class PanamaxCycleButton(PanamaxEntity, ButtonEntity):
    """Turns one outlet off for CYCLE_OFF_SECONDS, then back on."""

    _attr_translation_key = "cycle_outlet"

    def __init__(self, coordinator: PanamaxCoordinator, outlet: int) -> None:
        super().__init__(coordinator, f"cycle_{outlet}")
        self._outlet = outlet
        self._attr_translation_placeholders = {"outlet": str(outlet)}

    async def async_press(self) -> None:
        await self.coordinator.async_send_command(f"#CYCLE {self._outlet}:{CYCLE_OFF_SECONDS}")
