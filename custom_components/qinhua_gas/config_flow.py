"""秦华燃气配置流。"""

from __future__ import annotations

import voluptuous as vol
from homeassistant import config_entries
from homeassistant.core import callback
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import QinhuaAuthError, QinhuaGasClient
from .const import (
    CONF_OPENID,
    CONF_POLL_MINUTES,
    DEFAULT_POLL_MINUTES,
    DOMAIN,
    MAX_POLL_MINUTES,
    MIN_POLL_MINUTES,
)

_POLL_VALIDATOR = vol.All(
    vol.Coerce(int), vol.Range(min=MIN_POLL_MINUTES, max=MAX_POLL_MINUTES)
)


class QinhuaGasConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    """首次添加：填 openid 与轮询间隔。"""

    VERSION = 1

    async def async_step_user(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            openid = str(user_input[CONF_OPENID]).strip()
            session = async_get_clientsession(self.hass)
            client = QinhuaGasClient(session, openid)
            try:
                await client.authenticate()
                cards = await client.call("user_card", {"userId": openid})
            except QinhuaAuthError:
                errors["base"] = "invalid_auth"
            except Exception:  # noqa: BLE001
                errors["base"] = "cannot_connect"
            else:
                if not isinstance(cards, list) or not cards:
                    errors["base"] = "no_card"
                else:
                    await self.async_set_unique_id(openid)
                    self._abort_if_unique_id_configured()
                    return self.async_create_entry(
                        title="秦华燃气",
                        data={
                            CONF_OPENID: openid,
                            CONF_POLL_MINUTES: int(user_input[CONF_POLL_MINUTES]),
                        },
                    )

        schema = vol.Schema(
            {
                vol.Required(CONF_OPENID): str,
                vol.Optional(CONF_POLL_MINUTES, default=DEFAULT_POLL_MINUTES): _POLL_VALIDATOR,
            }
        )
        return self.async_show_form(step_id="user", data_schema=schema, errors=errors)

    async def async_step_reauth(self, entry_data):
        return await self.async_step_reauth_confirm()

    async def async_step_reauth_confirm(self, user_input=None):
        errors: dict[str, str] = {}
        if user_input is not None:
            openid = str(user_input[CONF_OPENID]).strip()
            session = async_get_clientsession(self.hass)
            client = QinhuaGasClient(session, openid)
            try:
                await client.authenticate()
                cards = await client.call("user_card", {"userId": openid})
            except QinhuaAuthError:
                errors["base"] = "invalid_auth"
            except Exception:  # noqa: BLE001
                errors["base"] = "cannot_connect"
            else:
                if not isinstance(cards, list) or not cards:
                    errors["base"] = "no_card"
                else:
                    entry = self._get_reauth_entry()
                    return self.async_update_reload_and_abort(
                        entry,
                        data_updates={CONF_OPENID: openid},
                    )

        schema = vol.Schema({vol.Required(CONF_OPENID): str})
        return self.async_show_form(
            step_id="reauth_confirm", data_schema=schema, errors=errors
        )

    @staticmethod
    @callback
    def async_get_options_flow(config_entry):
        return QinhuaGasOptionsFlow()


class QinhuaGasOptionsFlow(config_entries.OptionsFlow):
    """只允许改轮询间隔。"""

    async def async_step_init(self, user_input=None):
        if user_input is not None:
            return self.async_create_entry(title="", data=user_input)

        current = self.config_entry.options.get(
            CONF_POLL_MINUTES,
            self.config_entry.data.get(CONF_POLL_MINUTES, DEFAULT_POLL_MINUTES),
        )
        schema = vol.Schema(
            {vol.Required(CONF_POLL_MINUTES, default=current): _POLL_VALIDATOR}
        )
        return self.async_show_form(step_id="init", data_schema=schema)
