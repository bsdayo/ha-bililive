"""Publish Bilibili live chat messages on the Home Assistant event bus."""

import asyncio
from contextlib import suppress

from aiohttp import ClientError, CookieJar
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .client import AuthenticationError, BiliLiveClient, BiliLiveError
from .const import CONF_ROOM_ID, CONF_SESSDATA, DOMAIN, EVENT_DANMAKU

type BiliLiveConfigEntry = ConfigEntry[asyncio.Task[None]]


async def async_setup_entry(hass: HomeAssistant, entry: BiliLiveConfigEntry) -> bool:
    """Connect one room and start receiving messages."""
    session = async_create_clientsession(hass, cookie_jar=CookieJar(quote_cookie=False))
    client = BiliLiveClient(
        session, entry.data[CONF_ROOM_ID], entry.data.get(CONF_SESSDATA, "")
    )
    try:
        await client.async_prepare()
    except AuthenticationError as err:
        raise ConfigEntryAuthFailed("SESSDATA has expired") from err
    except (BiliLiveError, ClientError, TimeoutError) as err:
        raise ConfigEntryNotReady(str(err)) from err

    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, str(client.room_id))},
        name=f"Bilibili {client.room_id}",
        manufacturer="Bilibili",
        model="Live room",
        entry_type=dr.DeviceEntryType.SERVICE,
        configuration_url=f"https://live.bilibili.com/{client.room_id}",
    )

    async def receive() -> None:
        try:
            await client.async_run(
                lambda message: hass.bus.async_fire(
                    EVENT_DANMAKU, {**message, "device_id": device.id}
                )
            )
        except AuthenticationError:
            entry.async_start_reauth(hass)

    entry.runtime_data = entry.async_create_background_task(
        hass, receive(), f"bililive_{entry.data[CONF_ROOM_ID]}"
    )
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BiliLiveConfigEntry) -> bool:
    """Close the connection before Home Assistant releases its session."""
    entry.runtime_data.cancel()
    with suppress(asyncio.CancelledError):
        await entry.runtime_data
    return True
