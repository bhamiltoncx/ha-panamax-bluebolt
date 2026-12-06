"""Binary sensor platform for Panamax fault indicators."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PanamaxState
from .coordinator import PanamaxConfigEntry, PanamaxCoordinator
from .helpers import PanamaxEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PanamaxFaultDescription(BinarySensorEntityDescription):
    is_fault: Callable[[PanamaxState], bool]


FAULT_SENSORS: tuple[PanamaxFaultDescription, ...] = (
    PanamaxFaultDescription(
        key="power", translation_key="power", is_fault=lambda s: not s.power_ok
    ),
    PanamaxFaultDescription(
        key="breaker", translation_key="breaker", is_fault=lambda s: not s.breaker_ok
    ),
    PanamaxFaultDescription(
        key="wire_fault", translation_key="wire_fault", is_fault=lambda s: not s.wire_fault_ok
    ),
    PanamaxFaultDescription(
        key="temperature", translation_key="temperature", is_fault=lambda s: not s.temperature_ok
    ),
    PanamaxFaultDescription(key="avm", translation_key="avm", is_fault=lambda s: not s.avm_ok),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PanamaxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(PanamaxFaultSensor(coordinator, desc) for desc in FAULT_SENSORS)


class PanamaxFaultSensor(PanamaxEntity, BinarySensorEntity):
    """On when the PDU reports a fault."""

    entity_description: PanamaxFaultDescription
    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _attr_entity_category = EntityCategory.DIAGNOSTIC

    def __init__(
        self, coordinator: PanamaxCoordinator, description: PanamaxFaultDescription
    ) -> None:
        super().__init__(coordinator, f"fault_{description.key}")
        self.entity_description = description

    @property
    def is_on(self) -> bool:
        return self.entity_description.is_fault(self.coordinator.data)
