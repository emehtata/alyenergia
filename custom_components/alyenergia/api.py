from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any
from urllib.parse import quote
from zoneinfo import ZoneInfo

import aiohttp
import json

from .const import API_URL
from .pricing import PriceSettings

_HELSINKI = ZoneInfo("Europe/Helsinki")
_REJECTED_TOKEN_STATUSES = (400, 401, 403)


class AlyenergiaApi:
    def __init__(self, session: aiohttp.ClientSession, username: str, password: str, refresh_token: str | None = None) -> None:
        self.session = session
        self.username = username
        self.password = password
        self.access_token: str | None = None
        self.refresh_token = refresh_token
        self.prices = PriceSettings()

    async def async_login(self) -> None:
        data = await self._request("auth.login", {"email": self.username, "password": self.password})
        self._set_tokens(data)

    async def async_refresh(self) -> None:
        if not self.refresh_token:
            await self.async_login()
            return
        try:
            data = await self._request("auth.refresh", {"refreshToken": self.refresh_token})
        except aiohttp.ClientResponseError as err:
            if err.status not in _REJECTED_TOKEN_STATUSES:
                raise
            self.refresh_token = None
            await self.async_login()
            return
        self._set_tokens(data)

    def _set_tokens(self, data: dict[str, Any]) -> None:
        self.access_token = data["accessToken"]
        self.refresh_token = data.get("refreshToken", self.refresh_token)

    async def _request(self, procedure: str, payload: dict[str, Any]) -> Any:
        headers = {"content-type": "application/json"}
        async with self.session.post(API_URL + procedure, json=payload, headers=headers) as response:
            response.raise_for_status()
            body = await response.json()
        return body["result"]["data"]

    async def _query(self, procedure: str, payload: dict[str, Any]) -> Any:
        headers = {"authorization": f"Bearer {self.access_token}"}
        url = f"{API_URL}{procedure}?input={quote(json.dumps(payload, separators=(',', ':')))}"
        async with self.session.get(url, headers=headers) as response:
            if response.status == 401:
                await self.async_refresh()
                headers["authorization"] = f"Bearer {self.access_token}"
                async with self.session.get(url, headers=headers) as retry:
                    retry.raise_for_status()
                    return (await retry.json())["result"]["data"]
            response.raise_for_status()
            return (await response.json())["result"]["data"]

    async def async_get_object(self) -> dict[str, Any]:
        user = await self._query("user.currentUser", {})
        account = user.get("user", user)
        objects = await self._query("user.getObjects", {"userId": account["id"]})
        if not objects:
            raise ValueError("No electricity object found")
        return objects[0]

    async def async_hourly_consumption(self, object_id: Any, start: datetime, end: datetime) -> dict[datetime, float]:
        kwh_by_utc_hour: dict[datetime, float] = {}
        for month_start, month_end in _calendar_months_between(start, end):
            data = await self._query("objects.getConsumption", {"objectId": object_id, "from": month_start.isoformat(), "to": month_end.isoformat()})
            for reading in data.get("groupedData", []) or []:
                if not reading.get("utcStartHour") or reading.get("kwh") is None:
                    continue
                hour = _parse_utc(reading["utcStartHour"]).replace(minute=0, second=0, microsecond=0)
                if start <= hour < end:
                    kwh_by_utc_hour[hour] = float(reading["kwh"])
        return kwh_by_utc_hour

    async def async_daily_total_price_eur_per_kwh(self, object_data: dict[str, Any], start: datetime, end: datetime) -> dict[date, float]:
        price_by_local_date: dict[date, float] = {}
        for month_start, month_end in _calendar_months_between(start, end):
            days = await self._query("objects.getInvoiceAccumulation", self._invoice_accumulation_payload(object_data, month_start, month_end, "day"))
            for day in days if isinstance(days, list) else []:
                energy_and_transfer_cents = self._energy_and_transfer_cents_per_kwh(day)
                if not day.get("time") or energy_and_transfer_cents is None:
                    continue
                local_date = _parse_utc(day["time"]).astimezone(_HELSINKI).date()
                price_by_local_date[local_date] = (energy_and_transfer_cents + self.prices.taxes_cents_per_kwh) / 100
        return price_by_local_date

    def _energy_and_transfer_cents_per_kwh(self, accumulation: dict[str, Any]) -> float | None:
        transfer_override = self.prices.transfer_price_cents_per_kwh_override
        if transfer_override is not None and accumulation.get("avgPricePerConsumption") is not None:
            return float(accumulation["avgPricePerConsumption"]) + transfer_override
        cents = accumulation.get("avgPricePerConsumptionWithTransfer", accumulation.get("avgPricePerConsumption"))
        return None if cents is None else float(cents)

    def _invoice_accumulation_payload(self, object_data: dict[str, Any], start: datetime, end: datetime, group_by: str) -> dict[str, Any]:
        is_spot_contract = object_data.get("contractType") == "spot"
        price = self.prices.margin_cents_per_kwh(object_data) if is_spot_contract else float(object_data.get("fixedPrice") or 0)
        return {"objectId": object_data["id"], "from": start.isoformat(), "to": end.isoformat(), "isSpotMargin": is_spot_contract, "price": price, "groupBy": group_by}

    async def async_data(self, object_data: dict[str, Any] | None = None) -> dict[str, Any]:
        if object_data is None:
            object_data = await self.async_get_object()
        object_id = object_data["id"]
        contract_id = object_data["synerallContractId"]
        now = datetime.now(_HELSINKI)
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        if month_start.month == 1:
            previous_start = month_start.replace(year=month_start.year - 1, month=12)
        else:
            previous_start = month_start.replace(month=month_start.month - 1)
        current = await self._query("objects.getConsumption", {"objectId": object_id, "from": month_start.isoformat(), "to": now.isoformat()})
        previous = await self._query("objects.getConsumption", {"objectId": object_id, "from": previous_start.isoformat(), "to": month_start.isoformat()})
        invoice_current = await self._query("objects.getInvoiceAccumulation", self._invoice_accumulation_payload(object_data, month_start, now, "month"))
        invoice_previous = await self._query("objects.getInvoiceAccumulation", self._invoice_accumulation_payload(object_data, previous_start, month_start, "month"))
        invoices = await self._query("synerall.invoices", {"contractId": contract_id})
        daily_consumption: dict[str, float] = {}
        for period in (previous, current):
            for reading in period.get("groupedData", []):
                local_time = reading.get("localTime", {})
                date = "{year:04d}-{month:02d}-{day:02d}".format(
                    year=int(local_time.get("year", 0)),
                    month=int(local_time.get("month", 0)),
                    day=int(local_time.get("day", 0)),
                )
                daily_consumption[date] = daily_consumption.get(date, 0.0) + float(reading.get("kwh", 0))
        latest_reported_date = max(daily_consumption, default=None)
        current_kwh = float(current.get("totalConsumption", 0))
        previous_kwh = float(previous.get("totalConsumption", 0))
        hours_with_data_this_month = len({reading.get("utcStartHour") for reading in current.get("groupedData", []) or [] if reading.get("utcStartHour")})
        share_of_month_with_data = min(1.0, hours_with_data_this_month / hours_in_month(month_start))
        current_costs = self._costs_by_invoice(object_data, invoice_current, current_kwh, share_of_month_with_data)
        previous_costs = self._costs_by_invoice(object_data, invoice_previous, previous_kwh, share_of_month=1.0)
        latest_invoice = max(invoices, key=lambda item: item.get("IssuedDate", "")) if invoices else {}
        return {
            "latest_daily_consumption": daily_consumption.get(latest_reported_date) if latest_reported_date else None,
            "latest_reported_date": latest_reported_date,
            "current_consumption": current_kwh,
            "current_cost": current_costs["total_eur"],
            "current_cost_breakdown": current_costs,
            "current_mean_price": _mean_energy_price_cents(invoice_current, current_kwh),
            "previous_consumption": previous_kwh,
            "previous_cost": previous_costs["total_eur"],
            "previous_cost_breakdown": previous_costs,
            "previous_mean_price": _mean_energy_price_cents(invoice_previous, previous_kwh),
            "latest_invoice_balance": latest_invoice.get("Balance"),
            "latest_invoice_date": latest_invoice.get("IssuedDate"),
        }

    def _costs_by_invoice(self, object_data: dict[str, Any], accumulation: Any, kwh: float, share_of_month: float) -> dict[str, float]:
        energy = _sum_field(accumulation, "invoiceAccumulationInEur")
        transfer_override = self.prices.transfer_price_cents_per_kwh_override
        if transfer_override is not None:
            transfer = kwh * transfer_override / 100
        else:
            transfer = _sum_field(accumulation, "invoiceAccumulationWithTransferInEur") - energy
        taxes = kwh * self.prices.taxes_cents_per_kwh / 100
        sales_base_fee = self.prices.sales_base_fee_eur(object_data) * share_of_month
        transfer_base_fee = self.prices.transfer_base_fee_eur(object_data) * share_of_month
        sales_total = energy + sales_base_fee
        transfer_total = transfer + taxes + transfer_base_fee
        return {
            "sales_energy_eur": round(energy, 2),
            "sales_base_fee_eur": round(sales_base_fee, 2),
            "sales_total_eur": round(sales_total, 2),
            "transfer_energy_eur": round(transfer, 2),
            "transfer_taxes_eur": round(taxes, 2),
            "transfer_base_fee_eur": round(transfer_base_fee, 2),
            "transfer_total_eur": round(transfer_total, 2),
            "total_eur": round(sales_total + transfer_total, 2),
        }


def _mean_energy_price_cents(accumulation: Any, kwh: float) -> float | None:
    items = _as_list(accumulation)
    if len(items) == 1 and items[0].get("avgPricePerConsumption") is not None:
        return round(float(items[0]["avgPricePerConsumption"]), 3)
    energy_eur = _sum_field(accumulation, "invoiceAccumulationInEur")
    return round(energy_eur / kwh * 100, 3) if kwh else None


def _sum_field(accumulation: Any, field: str) -> float:
    return sum(float(item.get(field) or 0) for item in _as_list(accumulation))


def _as_list(value: Any) -> list[dict[str, Any]]:
    if not value:
        return []
    return value if isinstance(value, list) else [value]


def _parse_utc(timestamp: str) -> datetime:
    return datetime.fromisoformat(timestamp.replace("Z", "+00:00")).astimezone(timezone.utc)


def hours_in_month(moment: datetime) -> float:
    local = moment.astimezone(_HELSINKI)
    month_start = datetime(local.year, local.month, 1, tzinfo=_HELSINKI)
    return _elapsed_hours(month_start, _start_of_next_month(month_start))


def _elapsed_hours(start: datetime, end: datetime) -> float:
    return (end.astimezone(timezone.utc) - start.astimezone(timezone.utc)).total_seconds() / 3600


def _start_of_next_month(moment: datetime) -> datetime:
    local = moment.astimezone(_HELSINKI)
    if local.month == 12:
        return datetime(local.year + 1, 1, 1, tzinfo=_HELSINKI)
    return datetime(local.year, local.month + 1, 1, tzinfo=_HELSINKI)


def _calendar_months_between(start: datetime, end: datetime):
    cursor = start.astimezone(_HELSINKI)
    end_local = end.astimezone(_HELSINKI)
    while cursor < end_local:
        next_month = _start_of_next_month(cursor)
        yield cursor, min(next_month, end_local)
        cursor = next_month
