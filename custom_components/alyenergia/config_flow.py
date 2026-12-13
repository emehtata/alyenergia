from __future__ import annotations

import aiohttp
import voluptuous as vol
from homeassistant import config_entries
from homeassistant.const import CONF_PASSWORD, CONF_USERNAME
from homeassistant.data_entry_flow import FlowResult, section
from homeassistant.core import callback
from homeassistant.helpers import selector
from homeassistant.helpers.aiohttp_client import async_get_clientsession

from .api import AlyenergiaApi
from .const import (
    CONF_ELECTRICITY_TAX,
    CONF_MARGIN,
    CONF_REFRESH_TOKEN,
    CONF_SALES_BASE_FEE,
    CONF_SUPPLY_SECURITY_FEE,
    CONF_TRANSFER_BASE_FEE,
    CONF_TRANSFER_PRICE,
    DEFAULT_ELECTRICITY_TAX_CENTS_PER_KWH,
    DEFAULT_SUPPLY_SECURITY_FEE_CENTS_PER_KWH,
    DOMAIN,
)

SECTION_SALES = "sales"
SECTION_TRANSFER = "transfer"

_CENTS_PER_KWH = selector.NumberSelector(
    selector.NumberSelectorConfig(min=0, max=100, step="any", unit_of_measurement="c/kWh", mode=selector.NumberSelectorMode.BOX)
)
_EUR_PER_MONTH = selector.NumberSelector(
    selector.NumberSelectorConfig(min=0, max=1000, step="any", unit_of_measurement="€/kk", mode=selector.NumberSelectorMode.BOX)
)


class AlyenergiaConfigFlow(config_entries.ConfigFlow, domain=DOMAIN):
    VERSION = 1

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: config_entries.ConfigEntry) -> AlyenergiaOptionsFlow:
        return AlyenergiaOptionsFlow()

    async def async_step_user(self, user_input: dict | None = None) -> FlowResult:
        errors: dict[str, str] = {}
        if user_input:
            username = user_input[CONF_USERNAME].strip()
            password = user_input[CONF_PASSWORD]
            api = AlyenergiaApi(async_get_clientsession(self.hass), username, password)
            try:
                await api.async_login()
                user = await api._query("user.currentUser", {})
            except (aiohttp.ClientError, KeyError, ValueError):
                errors["base"] = "invalid_auth"
            else:
                account = user.get("user", user)
                account_id = account.get("id")
                if account_id is None:
                    errors["base"] = "invalid_auth"
                    return self.async_show_form(
                        step_id="user",
                        data_schema=vol.Schema({vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): vol.All(str, vol.Length(min=1))}),
                        errors=errors,
                    )
                await self.async_set_unique_id(str(account_id))
                self._abort_if_unique_id_configured()
                return self.async_create_entry(
                    title="Vihrea Alyenergia",
                    data={CONF_USERNAME: username, CONF_PASSWORD: password, CONF_REFRESH_TOKEN: api.refresh_token},
                )
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema({vol.Required(CONF_USERNAME): str, vol.Required(CONF_PASSWORD): vol.All(str, vol.Length(min=1))}),
            errors=errors,
        )


class AlyenergiaOptionsFlow(config_entries.OptionsFlow):
    async def async_step_init(self, user_input: dict | None = None) -> FlowResult:
        if user_input is not None:
            return self.async_create_entry(data={**user_input[SECTION_SALES], **user_input[SECTION_TRANSFER]})
        options = self.config_entry.options
        coordinator = self.hass.data.get(DOMAIN, {}).get(self.config_entry.entry_id)
        api_values = (coordinator.object_data if coordinator else None) or {}

        def api_value(key: str) -> str:
            value = api_values.get(key)
            return "-" if value is None else str(value).replace(".", ",")

        def empty_means_api_value(key: str) -> vol.Optional:
            return vol.Optional(key, description={"suggested_value": options.get(key)})

        def required_with_default(key: str, default: float) -> vol.Required:
            return vol.Required(key, default=options.get(key, default))

        sales = vol.Schema(
            {
                empty_means_api_value(CONF_MARGIN): _CENTS_PER_KWH,
                empty_means_api_value(CONF_SALES_BASE_FEE): _EUR_PER_MONTH,
            }
        )
        transfer = vol.Schema(
            {
                empty_means_api_value(CONF_TRANSFER_PRICE): _CENTS_PER_KWH,
                empty_means_api_value(CONF_TRANSFER_BASE_FEE): _EUR_PER_MONTH,
                required_with_default(CONF_ELECTRICITY_TAX, DEFAULT_ELECTRICITY_TAX_CENTS_PER_KWH): _CENTS_PER_KWH,
                required_with_default(CONF_SUPPLY_SECURITY_FEE, DEFAULT_SUPPLY_SECURITY_FEE_CENTS_PER_KWH): _CENTS_PER_KWH,
            }
        )
        return self.async_show_form(
            step_id="init",
            data_schema=vol.Schema(
                {
                    vol.Required(SECTION_SALES): section(sales, {"collapsed": False}),
                    vol.Required(SECTION_TRANSFER): section(transfer, {"collapsed": False}),
                }
            ),
            description_placeholders={
                "api_margin": api_value("spotMarginal"),
                "api_sales_base_fee": api_value("monthlyPrice"),
                "api_transfer_price": api_value("electricityTransferPricePerKwh"),
                "api_transfer_base_fee": api_value("electricityTransferMonthlyPrice"),
            },
        )
