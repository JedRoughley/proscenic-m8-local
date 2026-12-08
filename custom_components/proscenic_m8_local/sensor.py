"""Sensors for the Proscenic M8 Pro."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import PERCENTAGE, UnitOfArea, UnitOfTime
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.typing import StateType

from .const import (
    KEY_BATTERY,
    KEY_CLEAN_AREA,
    KEY_CLEAN_TIME,
    KEY_TOTAL_AREA,
    KEY_TOTAL_CLEANS,
    KEY_TOTAL_TIME,
)
from .coordinator import ProscenicConfigEntry, ProscenicLocalCoordinator
from .entity import ProscenicLocalEntity


@dataclass(frozen=True, kw_only=True)
class ProscenicSensorEntityDescription(SensorEntityDescription):
    """Describes a sensor backed by a single DPS value."""

    dps: str
    value_fn: Callable[[Any], StateType] = lambda value: value


SENSORS: tuple[ProscenicSensorEntityDescription, ...] = (
    ProscenicSensorEntityDescription(
        key="battery",
        dps=KEY_BATTERY,
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    ProscenicSensorEntityDescription(
        key="clean_time",
        translation_key="clean_time",
        dps=KEY_CLEAN_TIME,
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.MINUTES,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    ProscenicSensorEntityDescription(
        key="clean_area",
        translation_key="clean_area",
        dps=KEY_CLEAN_AREA,
        device_class=SensorDeviceClass.AREA,
        native_unit_of_measurement=UnitOfArea.SQUARE_METERS,
        state_class=SensorStateClass.MEASUREMENT,
    ),
    ProscenicSensorEntityDescription(
        key="total_cleans",
        translation_key="total_cleans",
        dps=KEY_TOTAL_CLEANS,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    ProscenicSensorEntityDescription(
        key="total_area",
        translation_key="total_area",
        dps=KEY_TOTAL_AREA,
        device_class=SensorDeviceClass.AREA,
        native_unit_of_measurement=UnitOfArea.SQUARE_METERS,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
    ProscenicSensorEntityDescription(
        key="total_time",
        translation_key="total_time",
        dps=KEY_TOTAL_TIME,
        device_class=SensorDeviceClass.DURATION,
        native_unit_of_measurement=UnitOfTime.HOURS,
        state_class=SensorStateClass.TOTAL_INCREASING,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProscenicConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Proscenic Local sensors from a config entry."""
    coordinator = entry.runtime_data
    async_add_entities(
        ProscenicLocalSensor(coordinator, description) for description in SENSORS
    )


class ProscenicLocalSensor(ProscenicLocalEntity, SensorEntity):
    """Sensor reporting a single DPS value."""

    entity_description: ProscenicSensorEntityDescription

    def __init__(
        self,
        coordinator: ProscenicLocalCoordinator,
        description: ProscenicSensorEntityDescription,
    ) -> None:
        """Initialize the sensor."""
        super().__init__(coordinator)
        self.entity_description = description
        self._attr_unique_id = f"{coordinator.device_id}_{description.key}"

    @property
    def native_value(self) -> StateType:
        """Return the sensor value."""
        if not self.coordinator.data:
            return None
        value = self.coordinator.data.get(self.entity_description.dps)
        if value is None:
            return None
        return self.entity_description.value_fn(value)
