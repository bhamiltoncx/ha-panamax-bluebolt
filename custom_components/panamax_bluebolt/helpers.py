"""Shared helpers used across all Panamax entity platforms."""

from __future__ import annotations

from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import CONF_MODEL, CONF_SW_VERSION, DOMAIN
from .coordinator import PanamaxConfigEntry, PanamaxCoordinator


class PanamaxEntity(CoordinatorEntity[PanamaxCoordinator]):
    """Base for every entity of one PDU, all on a single device."""

    _attr_has_entity_name = True

    def __init__(self, coordinator: PanamaxCoordinator, key: str) -> None:
        super().__init__(coordinator)
        entry: PanamaxConfigEntry = coordinator.config_entry
        self._attr_unique_id = f"{entry.entry_id}_{key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, entry.entry_id)},
            name=entry.title,
            manufacturer="Panamax",
            model=entry.data.get(CONF_MODEL),
            sw_version=entry.data.get(CONF_SW_VERSION),
        )
