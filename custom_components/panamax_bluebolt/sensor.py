"""Sensor platform for Panamax power monitoring."""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import (
    UnitOfApparentPower,
    UnitOfElectricCurrent,
    UnitOfElectricPotential,
    UnitOfPower,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddConfigEntryEntitiesCallback

from .const import PanamaxState, estimate_power_watts
from .coordinator import PanamaxConfigEntry, PanamaxCoordinator
from .helpers import PanamaxEntity

PARALLEL_UPDATES = 0


@dataclass(frozen=True, kw_only=True)
class PanamaxSensorDescription(SensorEntityDescription):
    value: Callable[[PanamaxState], float]


SENSORS: tuple[PanamaxSensorDescription, ...] = (
    PanamaxSensorDescription(
        key="voltage",
        translation_key="voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricPotential.VOLT,
        value=lambda s: s.voltage,
    ),
    PanamaxSensorDescription(
        key="current",
        translation_key="current",
        device_class=SensorDeviceClass.CURRENT,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfElectricCurrent.AMPERE,
        suggested_display_precision=1,
        value=lambda s: s.current,
    ),
    PanamaxSensorDescription(
        key="apparent_power",
        translation_key="apparent_power",
        device_class=SensorDeviceClass.APPARENT_POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfApparentPower.VOLT_AMPERE,
        value=lambda s: round(s.voltage * s.current, 1),
    ),
    # Volts x amps x 0.65, the same estimate the device's web UI shows; see
    # const.ASSUMED_POWER_FACTOR.
    PanamaxSensorDescription(
        key="estimated_power",
        translation_key="estimated_power",
        device_class=SensorDeviceClass.POWER,
        state_class=SensorStateClass.MEASUREMENT,
        native_unit_of_measurement=UnitOfPower.WATT,
        value=lambda s: estimate_power_watts(s.voltage, s.current),
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: PanamaxConfigEntry,
    async_add_entities: AddConfigEntryEntitiesCallback,
) -> None:
    coordinator = entry.runtime_data
    async_add_entities(PanamaxSensor(coordinator, desc) for desc in SENSORS)


class PanamaxSensor(PanamaxEntity, SensorEntity):
    entity_description: PanamaxSensorDescription

    def __init__(
        self, coordinator: PanamaxCoordinator, description: PanamaxSensorDescription
    ) -> None:
        super().__init__(coordinator, description.key)
        self.entity_description = description

    @property
    def native_value(self) -> float:
        return self.entity_description.value(self.coordinator.data)
