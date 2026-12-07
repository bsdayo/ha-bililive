"""Bilibili live rooms with a danmaku event entity."""

from aiohttp import ClientError, CookieJar
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import Platform
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ConfigEntryAuthFailed, ConfigEntryNotReady
from homeassistant.helpers.aiohttp_client import async_create_clientsession

from .client import AuthenticationError, BiliLiveClient, BiliLiveError
from .const import CONF_ROOM_ID, CONF_SESSDATA

PLATFORMS = [Platform.EVENT]

type BiliLiveConfigEntry = ConfigEntry[BiliLiveClient]


async def async_setup_entry(hass: HomeAssistant, entry: BiliLiveConfigEntry) -> bool:
    """Prepare one room and set up its event entity."""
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

    entry.runtime_data = client
    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def async_unload_entry(hass: HomeAssistant, entry: BiliLiveConfigEntry) -> bool:
    """Unload the entity, which stops its connection."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
