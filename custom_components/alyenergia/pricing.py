from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from .const import (
    CONF_ELECTRICITY_TAX,
    CONF_MARGIN,
    CONF_SALES_BASE_FEE,
    CONF_SUPPLY_SECURITY_FEE,
    CONF_TRANSFER_BASE_FEE,
    CONF_TRANSFER_PRICE,
    DEFAULT_ELECTRICITY_TAX_CENTS_PER_KWH,
    DEFAULT_SUPPLY_SECURITY_FEE_CENTS_PER_KWH,
)


@dataclass(frozen=True)
class PriceSettings:
    electricity_tax_cents_per_kwh: float = DEFAULT_ELECTRICITY_TAX_CENTS_PER_KWH
    supply_security_fee_cents_per_kwh: float = DEFAULT_SUPPLY_SECURITY_FEE_CENTS_PER_KWH
    margin_cents_per_kwh_override: float | None = None
    sales_base_fee_eur_override: float | None = None
    transfer_price_cents_per_kwh_override: float | None = None
    transfer_base_fee_eur_override: float | None = None

    @classmethod
    def from_options(cls, options: Mapping[str, Any]) -> PriceSettings:
        return cls(
            electricity_tax_cents_per_kwh=float(options.get(CONF_ELECTRICITY_TAX, DEFAULT_ELECTRICITY_TAX_CENTS_PER_KWH)),
            supply_security_fee_cents_per_kwh=float(options.get(CONF_SUPPLY_SECURITY_FEE, DEFAULT_SUPPLY_SECURITY_FEE_CENTS_PER_KWH)),
            margin_cents_per_kwh_override=_float_or_none(options.get(CONF_MARGIN)),
            sales_base_fee_eur_override=_float_or_none(options.get(CONF_SALES_BASE_FEE)),
            transfer_price_cents_per_kwh_override=_float_or_none(options.get(CONF_TRANSFER_PRICE)),
            transfer_base_fee_eur_override=_float_or_none(options.get(CONF_TRANSFER_BASE_FEE)),
        )

    @property
    def taxes_cents_per_kwh(self) -> float:
        return self.electricity_tax_cents_per_kwh + self.supply_security_fee_cents_per_kwh

    def margin_cents_per_kwh(self, object_data: dict[str, Any]) -> float:
        return _override_or_api_value(self.margin_cents_per_kwh_override, object_data, "spotMarginal")

    def sales_base_fee_eur(self, object_data: dict[str, Any]) -> float:
        return _override_or_api_value(self.sales_base_fee_eur_override, object_data, "monthlyPrice")

    def transfer_base_fee_eur(self, object_data: dict[str, Any]) -> float:
        return _override_or_api_value(self.transfer_base_fee_eur_override, object_data, "electricityTransferMonthlyPrice")

    def monthly_fees_eur(self, object_data: dict[str, Any]) -> float:
        return self.sales_base_fee_eur(object_data) + self.transfer_base_fee_eur(object_data)


def _override_or_api_value(override: float | None, object_data: dict[str, Any], api_key: str) -> float:
    return override if override is not None else float(object_data.get(api_key) or 0)


def _float_or_none(value: Any) -> float | None:
    return None if value in (None, "") else float(value)
