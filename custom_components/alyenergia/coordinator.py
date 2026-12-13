from __future__ import annotations

import datetime
import logging

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.aiohttp_client import async_get_clientsession
from homeassistant.helpers.update_coordinator import DataUpdateCoordinator, UpdateFailed

from .api import AlyenergiaApi
from .const import CONF_PASSWORD, CONF_REFRESH_TOKEN, CONF_USERNAME, DOMAIN
from .pricing import PriceSettings
from .statistics import async_import_statistics

_LOGGER = logging.getLogger(__name__)


class AlyenergiaCoordinator(DataUpdateCoordinator[dict]):
    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        self.entry = entry
        self.api = AlyenergiaApi(
            async_get_clientsession(hass),
            entry.data[CONF_USERNAME],
            entry.data[CONF_PASSWORD],
            entry.data.get(CONF_REFRESH_TOKEN),
        )
        self.api.prices = PriceSettings.from_options(entry.options)
        self.object_data: dict | None = None
        super().__init__(hass, _LOGGER, name=DOMAIN, update_interval=datetime.timedelta(days=1))

    async def _async_update_data(self) -> dict:
        try:
            if not self.api.access_token:
                await self.api.async_refresh()
            self.object_data = await self.api.async_get_object()
            result = await self.api.async_data(self.object_data)
        except Exception as err:
            raise UpdateFailed(f"Unable to fetch Vihrea Alyenergia data: {err}") from err
        try:
            await async_import_statistics(self.hass, self.api, self.object_data)
        except Exception:
            _LOGGER.exception("Alyenergia: hourly statistics import failed")
        if self.api.refresh_token != self.entry.data.get(CONF_REFRESH_TOKEN):
            self.hass.config_entries.async_update_entry(self.entry, data={**self.entry.data, CONF_REFRESH_TOKEN: self.api.refresh_token})
        return result
