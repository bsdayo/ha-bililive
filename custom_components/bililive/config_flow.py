"""UI configuration for BiliLive."""

from collections.abc import Mapping
from typing import Any

from aiohttp import ClientError, CookieJar
import probatio

from homeassistant.config_entries import ConfigEntry, ConfigFlow, ConfigFlowResult
from homeassistant.helpers.aiohttp_client import async_create_clientsession
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .client import AuthenticationError, BiliLiveClient, BiliLiveError, InvalidRoomError
from .const import CONF_ROOM_ID, CONF_SESSDATA, DOMAIN

_PASSWORD = TextSelector(TextSelectorConfig(type=TextSelectorType.PASSWORD))
_CREDENTIAL_SCHEMA = probatio.Schema(
    {probatio.Optional(probatio.Secret(CONF_SESSDATA), default=""): _PASSWORD}
)
_USER_SCHEMA = probatio.Schema(
    {
        probatio.Required(CONF_ROOM_ID): probatio.All(
            probatio.Coerce(int), probatio.Range(min=1)
        ),
        probatio.Optional(probatio.Secret(CONF_SESSDATA), default=""): _PASSWORD,
    }
)


class BiliLiveConfigFlow(ConfigFlow, domain=DOMAIN):
    """Configure a room or replace its login cookie."""

    VERSION = 1

    async def _async_validate(self, data: dict[str, Any]) -> tuple[int | None, str | None]:
        session = async_create_clientsession(
            self.hass, auto_cleanup=False, cookie_jar=CookieJar(quote_cookie=False)
        )
        try:
            client = BiliLiveClient(
                session, data[CONF_ROOM_ID], data.get(CONF_SESSDATA, "").strip()
            )
            return await client.async_prepare(), None
        except AuthenticationError:
            return None, "invalid_auth"
        except InvalidRoomError:
            return None, "invalid_room"
        except (BiliLiveError, ClientError, TimeoutError):
            return None, "cannot_connect"
        finally:
            session.detach()

    async def async_step_user(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        """Add a room, accepting either its short or full ID."""
        errors = {}
        if user_input is not None:
            room_id, error = await self._async_validate(user_input)
            if error is None:
                await self.async_set_unique_id(str(room_id))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title=f"Bilibili {room_id}",
                    data={
                        CONF_ROOM_ID: room_id,
                        CONF_SESSDATA: user_input.get(CONF_SESSDATA, "").strip(),
                    },
                )
            errors["base"] = error
        return self.async_show_form(
            step_id="user", data_schema=_USER_SCHEMA, errors=errors
        )

    async def async_step_reauth(
        self, entry_data: Mapping[str, Any]
    ) -> ConfigFlowResult:
        """Ask for a replacement cookie after login expires."""
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_credentials(
            "reauth_confirm", self._get_reauth_entry(), user_input
        )

    async def async_step_reconfigure(
        self, user_input: dict[str, Any] | None = None
    ) -> ConfigFlowResult:
        return await self._async_credentials(
            "reconfigure", self._get_reconfigure_entry(), user_input
        )

    async def _async_credentials(
        self, step_id: str, entry: ConfigEntry, user_input: dict[str, Any] | None
    ) -> ConfigFlowResult:
        """Replace the credential; blank explicitly selects anonymous mode."""
        errors = {}
        if user_input is not None:
            sessdata = user_input.get(CONF_SESSDATA, "").strip()
            _, error = await self._async_validate(
                {CONF_ROOM_ID: entry.data[CONF_ROOM_ID], CONF_SESSDATA: sessdata}
            )
            if error is None:
                return self.async_update_reload_and_abort(
                    entry, data_updates={CONF_SESSDATA: sessdata}
                )
            errors["base"] = error
        return self.async_show_form(
            step_id=step_id,
            data_schema=_CREDENTIAL_SCHEMA,
            errors=errors,
            description_placeholders={"room_id": str(entry.data[CONF_ROOM_ID])},
        )
