"""Vacuum entity for the Proscenic M8 Pro."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.vacuum import (
    StateVacuumEntity,
    VacuumActivity,
    VacuumEntityFeature,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import config_validation as cv, entity_platform
from homeassistant.helpers.entity_platform import AddEntitiesCallback
import voluptuous as vol

from .const import KEY_BATTERY
from .coordinator import ProscenicConfigEntry, ProscenicLocalCoordinator
from .entity import ProscenicLocalEntity

_LOGGER = logging.getLogger(__name__)

STATUS_TO_ACTIVITY = {
    # M8 Pro values (DPS 5). Anything containing "clean" (smart_clean, wall_clean, ...) is cleaning.
    "standby": VacuumActivity.IDLE,
    "sleep": VacuumActivity.IDLE,
    "paused": VacuumActivity.PAUSED,
    "goto_charge": VacuumActivity.RETURNING,
    "charging": VacuumActivity.DOCKED,
    "charge_done": VacuumActivity.DOCKED,
    "fault": VacuumActivity.ERROR,
}


async def async_setup_entry(
    hass: HomeAssistant,
    entry: ProscenicConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up Proscenic vacuum from a config entry."""
    async_add_entities([ProscenicLocalVacuum(entry.runtime_data)])
    entity_platform.async_get_current_platform().async_register_entity_service(
        "clean_rooms",
        {
            vol.Required("rooms"): vol.All(cv.ensure_list, [vol.Any(int, cv.string)]),
            vol.Optional("map_id"): vol.Coerce(int),
            vol.Optional("dps"): vol.In(["102", "107", "127"]),
        },
        "async_clean_rooms",
    )


class ProscenicLocalVacuum(ProscenicLocalEntity, StateVacuumEntity):
    """Representation of a Proscenic vacuum."""

    _attr_name = None
    _unrecorded_attributes = frozenset({"rooms", "areas"})
    _attr_supported_features = (
        VacuumEntityFeature.START
        | VacuumEntityFeature.PAUSE
        | VacuumEntityFeature.RETURN_HOME
        | VacuumEntityFeature.STATE
    )

    def __init__(self, coordinator: ProscenicLocalCoordinator) -> None:
        """Initialize the vacuum entity."""
        super().__init__(coordinator)
        self._attr_unique_id = coordinator.device_id

    @property
    def activity(self) -> VacuumActivity | None:
        """Return the current vacuum activity."""
        status = self.coordinator.status
        if status is None:
            return None

        activity = STATUS_TO_ACTIVITY.get(status)
        if activity is None and "clean" in status:
            activity = VacuumActivity.CLEANING
        if activity is None:
            _LOGGER.debug("Unmapped vacuum status: '%s'", status)
        return activity

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        if not self.coordinator.data:
            return {}
        attrs: dict[str, Any] = {"raw_status": self.coordinator.status}
        if (battery := self.coordinator.data.get(KEY_BATTERY)) is not None:
            attrs["battery_level"] = battery
        attrs["rooms"] = self.coordinator.rooms
        attrs["areas"] = self.coordinator.cleanable_areas
        return attrs

    async def async_start(self) -> None:
        """Start or resume cleaning."""
        await self.coordinator.async_start_cleaning()

    async def async_pause(self) -> None:
        """Pause cleaning."""
        await self.coordinator.async_pause()

    async def async_return_to_base(self, **kwargs: Any) -> None:
        """Return to charging dock."""
        await self.coordinator.async_return_home()

    async def async_clean_rooms(
        self, rooms: list[Any], map_id: int | None = None, dps: str = "102"
    ) -> None:
        """Clean only the given rooms or areas (ids or names from the Proscenic app)."""
        await self.coordinator.async_clean_rooms(rooms, map_id, dps)

