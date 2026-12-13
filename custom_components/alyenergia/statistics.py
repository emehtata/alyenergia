from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
import logging
from typing import Any
from zoneinfo import ZoneInfo

from homeassistant.components.recorder import get_instance
from homeassistant.components.recorder.models import StatisticData, StatisticMeanType, StatisticMetaData
from homeassistant.components.recorder.statistics import (
    async_add_external_statistics,
    get_last_statistics,
    statistics_during_period,
)
from homeassistant.core import HomeAssistant

from .api import AlyenergiaApi, hours_in_month
from .const import DAYS_REIMPORTED_FOR_LATE_CORRECTIONS, DOMAIN, HISTORY_MONTHS_ON_FIRST_IMPORT, STAT_CONSUMPTION, STAT_COST

_LOGGER = logging.getLogger(__name__)
_HELSINKI = ZoneInfo("Europe/Helsinki")

_METADATA: dict[str, StatisticMetaData] = {
    STAT_CONSUMPTION: StatisticMetaData(
        mean_type=StatisticMeanType.NONE,
        has_sum=True,
        name="Vihrea Alyenergia consumption",
        source=DOMAIN,
        statistic_id=STAT_CONSUMPTION,
        unit_class="energy",
        unit_of_measurement="kWh",
    ),
    STAT_COST: StatisticMetaData(
        mean_type=StatisticMeanType.NONE,
        has_sum=True,
        name="Vihrea Alyenergia cost",
        source=DOMAIN,
        statistic_id=STAT_COST,
        unit_class=None,
        unit_of_measurement="EUR",
    ),
}


@dataclass(frozen=True)
class _ImportWindow:
    first_hour: datetime
    sum_before_first_hour: float


async def async_import_statistics(hass: HomeAssistant, api: AlyenergiaApi, object_data: dict[str, Any]) -> None:
    now = datetime.now(timezone.utc)
    consumption_window = await _async_import_window(hass, STAT_CONSUMPTION, now)
    cost_window = await _async_import_window(hass, STAT_COST, now)
    earliest_hour = min(consumption_window.first_hour, cost_window.first_hour)
    kwh_by_hour = await api.async_hourly_consumption(object_data["id"], earliest_hour, now)
    start_of_current_hour = now.replace(minute=0, second=0, microsecond=0)
    finished_hours = sorted(hour for hour in kwh_by_hour if hour < start_of_current_hour)
    if not finished_hours:
        _LOGGER.info("Alyenergia: no new hourly consumption since %s", earliest_hour.isoformat())
        return

    hourly_kwh = [(hour, kwh_by_hour[hour]) for hour in finished_hours]
    hourly_costs = await _async_hourly_costs(api, object_data, cost_window, hourly_kwh, now)
    consumption_statistics = _cumulative_statistics(consumption_window, hourly_kwh)
    cost_statistics = _cumulative_statistics(cost_window, hourly_costs)

    if consumption_statistics:
        async_add_external_statistics(hass, _METADATA[STAT_CONSUMPTION], consumption_statistics)
    if cost_statistics:
        async_add_external_statistics(hass, _METADATA[STAT_COST], cost_statistics)
    _LOGGER.info(
        "Alyenergia: imported %d consumption hours and %d cost hours since %s",
        len(consumption_statistics),
        len(cost_statistics),
        earliest_hour.isoformat(),
    )


async def _async_import_window(hass: HomeAssistant, statistic_id: str, now: datetime) -> _ImportWindow:
    recorder = get_instance(hass)
    last = await recorder.async_add_executor_job(get_last_statistics, hass, 1, statistic_id, True, {"sum"})
    if not last.get(statistic_id):
        return _full_history_window(now)

    last_imported_hour = datetime.fromtimestamp(last[statistic_id][0]["start"], timezone.utc)
    first_hour = _local_midnight(last_imported_hour - timedelta(days=DAYS_REIMPORTED_FOR_LATE_CORRECTIONS))
    rows = await recorder.async_add_executor_job(
        statistics_during_period, hass, first_hour - timedelta(days=30), first_hour, {statistic_id}, "hour", None, {"sum"}
    )
    rows_before_window = [row for row in rows.get(statistic_id, []) if row["start"] < first_hour.timestamp()]
    if not rows_before_window:
        return _full_history_window(now)
    return _ImportWindow(first_hour, float(rows_before_window[-1]["sum"] or 0.0))


def _full_history_window(now: datetime) -> _ImportWindow:
    local = now.astimezone(_HELSINKI)
    first_month_index = local.year * 12 + local.month - 1 - HISTORY_MONTHS_ON_FIRST_IMPORT
    first_hour = datetime(first_month_index // 12, first_month_index % 12 + 1, 1, tzinfo=_HELSINKI)
    return _ImportWindow(first_hour, 0.0)


async def _async_hourly_costs(
    api: AlyenergiaApi,
    object_data: dict[str, Any],
    window: _ImportWindow,
    hourly_kwh: list[tuple[datetime, float]],
    now: datetime,
) -> list[tuple[datetime, float]]:
    hourly_kwh_in_window = [(hour, kwh) for hour, kwh in hourly_kwh if hour >= window.first_hour]
    if not hourly_kwh_in_window:
        return []
    try:
        price_by_date = await api.async_daily_total_price_eur_per_kwh(object_data, _local_midnight(hourly_kwh_in_window[0][0]), now)
    except Exception as err:
        _LOGGER.warning("Alyenergia: could not fetch daily prices, skipping cost statistics: %s", err)
        return []

    monthly_fees = api.prices.monthly_fees_eur(object_data)
    hourly_costs: list[tuple[datetime, float]] = []
    for hour, kwh in hourly_kwh_in_window:
        price = price_by_date.get(_local_date(hour))
        if price is None:
            break
        hourly_costs.append((hour, kwh * price + monthly_fees / hours_in_month(hour)))
    return hourly_costs


def _cumulative_statistics(window: _ImportWindow, hourly_values: Iterable[tuple[datetime, float]]) -> list[StatisticData]:
    running_sum = window.sum_before_first_hour
    statistics: list[StatisticData] = []
    for hour, value in hourly_values:
        if hour < window.first_hour:
            continue
        running_sum += value
        statistics.append(StatisticData(start=hour, state=value, sum=running_sum))
    return statistics


def _local_midnight(moment: datetime) -> datetime:
    local = moment.astimezone(_HELSINKI)
    return datetime(local.year, local.month, local.day, tzinfo=_HELSINKI)


def _local_date(moment: datetime) -> date:
    return moment.astimezone(_HELSINKI).date()
