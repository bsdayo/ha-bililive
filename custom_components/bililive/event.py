"""Expose each room's danmaku as a Home Assistant event entity."""

import asyncio
from contextlib import suppress

from homeassistant.components.event import EventEntity
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from . import BiliLiveConfigEntry
from .client import AuthenticationError
from .const import DOMAIN


async def async_setup_entry(
    hass: HomeAssistant,
    entry: BiliLiveConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Add the room's event entity."""
    async_add_entities([BiliLiveEvent(entry)])


class BiliLiveEvent(EventEntity):
    """The most recently received danmaku."""

    _attr_has_entity_name = True
    _attr_should_poll = False
    _attr_translation_key = "danmaku"

    _task: asyncio.Task[None]

    def __init__(self, entry: BiliLiveConfigEntry) -> None:
        self._entry = entry
        self._attr_event_types = ["danmaku"]
        room_id = entry.runtime_data.room_id
        self._attr_unique_id = f"{room_id}_danmaku"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, str(room_id))},
            name=f"Bilibili {room_id}",
            manufacturer="Bilibili",
            model="Live room",
            entry_type=DeviceEntryType.SERVICE,
            configuration_url=f"https://live.bilibili.com/{room_id}",
        )

    async def async_added_to_hass(self) -> None:
        await super().async_added_to_hass()
        self._task = self._entry.async_create_background_task(
            self.hass, self._async_receive(), f"bililive_{self.unique_id}"
        )

    async def async_will_remove_from_hass(self) -> None:
        self._task.cancel()
        with suppress(asyncio.CancelledError):
            await self._task
        await super().async_will_remove_from_hass()

    async def _async_receive(self) -> None:
        try:
            await self._entry.runtime_data.async_run(self._async_danmaku)
        except AuthenticationError:
            self._attr_available = False
            self.async_write_ha_state()
            self._entry.async_start_reauth(self.hass)

    @callback
    def _async_danmaku(self, message: dict) -> None:
        self._trigger_event("danmaku", message)
        self.async_write_ha_state()
