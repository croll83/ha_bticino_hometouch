"""Button platform for BTicino Hometouch."""
from __future__ import annotations

import logging
from typing import Any

from homeassistant.components.button import ButtonEntity, ButtonDeviceClass
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers import entity_registry as er
from homeassistant.helpers.entity import DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN
from .coordinator import BticinoCoordinator
from .sip_client import MediaMode

_LOGGER = logging.getLogger(__name__)



async def async_setup_entry(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up BTicino Hometouch buttons."""
    coordinator: BticinoCoordinator = hass.data[DOMAIN][entry.entry_id]

    entities: list[ButtonEntity] = []

    # Add door lock buttons
    for lock_id in range(1, coordinator.num_locks + 1):
        entities.append(BticinoDoorLockButton(coordinator, entry, lock_id))

    # Auxiliary activations (stair light): one button per configured address
    aux_addresses = coordinator.aux_addresses
    for index, address in enumerate(aux_addresses, start=1):
        entities.append(BticinoAuxActivationButton(coordinator, entry, index, address))
    _async_remove_stale_aux_buttons(hass, entry, aux_addresses)

    # Add call control buttons
    entities.append(BticinoHangupCallButton(coordinator, entry))

    # Add video call button for each outdoor station
    for station_id in range(1, coordinator.num_cameras + 1):
        entities.append(BticinoViewVideoButton(coordinator, entry, station_id))

    # Audio button removed - audio is not supported by BTicino gateway

    async_add_entities(entities)


class BticinoDoorLockButton(CoordinatorEntity, ButtonEntity):
    """Button to unlock a door."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BticinoCoordinator,
        entry: ConfigEntry,
        lock_id: int,
    ) -> None:
        """Initialize the button."""
        super().__init__(coordinator)
        self._lock_id = lock_id
        self._attr_unique_id = f"{entry.entry_id}_lock_{lock_id}"
        self._attr_name = f"Unlock Door {lock_id}"
        self._attr_icon = "mdi:door-open"
        # Force specific entity_id regardless of device name
        self.entity_id = f"button.bticino_hometouch_unlock_door_{lock_id}"

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.entry.entry_id)},
            name="BTicino Hometouch",
            manufacturer="BTicino",
            model="Door Entry Touch",
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        return {
            "lock_id": self._lock_id,
        }

    async def async_press(self) -> None:
        """Handle button press."""
        _LOGGER.info("Unlocking door %d", self._lock_id)
        success = await self.coordinator.async_unlock_door(self._lock_id)
        if not success:
            _LOGGER.error("Failed to unlock door %d", self._lock_id)


def _aux_unique_id(entry: ConfigEntry, address: int) -> str:
    """Unique ID of an auxiliary activation button (bound to the address)."""
    return f"{entry.entry_id}_aux_{address}"


def _async_remove_stale_aux_buttons(
    hass: HomeAssistant, entry: ConfigEntry, aux_addresses: list[int]
) -> None:
    """Drop registry entries of auxiliary buttons whose address was removed."""
    registry = er.async_get(hass)
    prefix = f"{entry.entry_id}_aux_"
    keep = {_aux_unique_id(entry, address) for address in aux_addresses}
    for reg_entry in er.async_entries_for_config_entry(registry, entry.entry_id):
        if (
            reg_entry.domain == "button"
            and reg_entry.unique_id.startswith(prefix)
            and reg_entry.unique_id not in keep
        ):
            _LOGGER.info("Removing auxiliary activation button %s", reg_entry.entity_id)
            registry.async_remove(reg_entry.entity_id)


class BticinoAuxActivationButton(CoordinatorEntity, ButtonEntity):
    """Button for an auxiliary activation (e.g. stair light): *8*21 + *8*22."""

    _attr_has_entity_name = True
    _attr_translation_key = "stair_light"

    def __init__(
        self,
        coordinator: BticinoCoordinator,
        entry: ConfigEntry,
        index: int,
        address: int,
    ) -> None:
        """Initialize the button."""
        super().__init__(coordinator)
        self._index = index
        self._address = address
        self._attr_unique_id = _aux_unique_id(entry, address)
        self._attr_translation_placeholders = {"index": str(index)}
        self._attr_icon = "mdi:stairs"
        # Force specific entity_id regardless of device name (like the locks)
        self.entity_id = f"button.bticino_hometouch_stair_light_{index}"

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.entry.entry_id)},
            name="BTicino Hometouch",
            manufacturer="BTicino",
            model="Door Entry Touch",
        )

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        return {
            "address": self._address,
        }

    async def async_press(self) -> None:
        """Handle button press."""
        _LOGGER.info("Activating stair light %d (address %d)", self._index, self._address)
        success = await self.coordinator.async_activate_aux(self._address)
        if not success:
            _LOGGER.error(
                "Failed to activate stair light %d (address %d)", self._index, self._address
            )


class BticinoHangupCallButton(CoordinatorEntity, ButtonEntity):
    """Button to hangup a call."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BticinoCoordinator,
        entry: ConfigEntry,
    ) -> None:
        """Initialize the button."""
        super().__init__(coordinator)
        self._attr_unique_id = f"{entry.entry_id}_hangup_call"
        self._attr_name = "Hangup Call"
        self._attr_icon = "mdi:phone-hangup"
        # Force specific entity_id regardless of device name
        self.entity_id = "button.bticino_hometouch_hangup_call"

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.entry.entry_id)},
            name="BTicino Hometouch",
            manufacturer="BTicino",
            model="Door Entry Touch",
        )

    @property
    def available(self) -> bool:
        """Return True if there's an active call."""
        return self.coordinator.has_active_call

    async def async_press(self) -> None:
        """Handle button press."""
        _LOGGER.info("Hanging up call")
        success = await self.coordinator.async_hangup_call()
        if not success:
            _LOGGER.error("Failed to hangup call")


class BticinoViewVideoButton(CoordinatorEntity, ButtonEntity):
    """Button to view video from outdoor station."""

    _attr_has_entity_name = True

    def __init__(
        self,
        coordinator: BticinoCoordinator,
        entry: ConfigEntry,
        station_id: int,
    ) -> None:
        """Initialize the button."""
        super().__init__(coordinator)
        self._station_id = station_id
        self._attr_unique_id = f"{entry.entry_id}_view_video_{station_id}"
        self._attr_name = f"View Video Station {station_id}"
        self._attr_icon = "mdi:doorbell-video"
        # Force specific entity_id regardless of device name
        self.entity_id = f"button.bticino_hometouch_view_video_station_{station_id}"

    @property
    def device_info(self) -> DeviceInfo:
        """Return device info."""
        return DeviceInfo(
            identifiers={(DOMAIN, self.coordinator.entry.entry_id)},
            name="BTicino Hometouch",
            manufacturer="BTicino",
            model="Door Entry Touch",
        )

    @property
    def available(self) -> bool:
        """Return True if no call is in progress."""
        return self.coordinator.is_registered and not self.coordinator.has_active_call

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Return extra state attributes."""
        return {
            "station_id": self._station_id,
        }

    async def async_press(self) -> None:
        """Handle button press - initiate video-only call (audio not supported)."""
        _LOGGER.info("Starting video call to station %d", self._station_id)
        success = await self.coordinator.async_initiate_call(
            self._station_id,
            MediaMode.VIDEO_ONLY
        )
        if success:
            _LOGGER.info("Video call started to station %d", self._station_id)
        else:
            _LOGGER.error("Failed to start video call to station %d", self._station_id)


# BticinoEnableAudioButton removed - audio is not supported by BTicino gateway
# The gateway systematically rejects audio SDP offers from non-Linphone clients
