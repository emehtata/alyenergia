# Vihrea Alyenergia

Home Assistant custom integration for the Vihrea Alyenergia customer portal.

This is an unofficial community integration. It is not affiliated with or supported by Vihrea Alyenergia, and it is provided without warranty.

The integration retrieves consumption, billing, and invoice data from the Alyenergia portal and imports hourly consumption and cost into the Home Assistant Energy dashboard. Spot prices are intentionally not included as sensors because they are already available through the Nordpool integration.

## Installation

### HACS

1. In HACS, open **Integrations** and search for **Vihrea Alyenergia**.
2. Install the integration.
3. Restart Home Assistant.
4. Open **Settings > Devices & services**.
5. Select **Add integration** and search for **Vihrea Alyenergia**.
6. Enter your Alyenergia portal email address and password.

### Manual installation

Copy `custom_components/alyenergia/` from this repository into your Home Assistant `config/custom_components/` directory:

   ```text
   config/
   └── custom_components/
       └── alyenergia/
   ```

Restart Home Assistant, then add the integration from **Settings > Devices & services**.

## Sensors

The integration provides:

- Current month consumption
- Current month cost
- Current month mean price
- Previous month consumption
- Previous month cost
- Previous month mean price
- Latest reported day consumption
- Latest reported day date
- Latest invoice balance

Consumption values are reported in kWh. Costs and invoice balances are reported in EUR.

The monthly cost is the total of both invoices: electricity sales (energy and base fee) and grid transfer (transfer, electricity taxes and base fee). The cost sensors have the split as attributes: `sales_energy_eur`, `sales_base_fee_eur`, `sales_total_eur`, `transfer_energy_eur`, `transfer_taxes_eur`, `transfer_base_fee_eur`, `transfer_total_eur` and `total_eur`. For the current month, the base fees are included for the share of the month that already has consumption data.

The mean price is the consumption-weighted energy price in c/kWh, including VAT and the contract margin but excluding transfer, as calculated by the Alyenergia portal.

## Energy dashboard

The integration imports hourly data as external statistics:

- `alyenergia:grid_consumption` (kWh)
- `alyenergia:grid_cost` (EUR)

Add them in **Settings > Dashboards > Energy** as grid consumption with the cost statistic.

On the first update, the history is imported from the start of the contract (up to 24 months). Later updates re-import the last three days, so late corrections from the grid company are picked up.

The hourly cost is the hourly consumption multiplied by the day's average total price per kWh (energy, margin, transfer and taxes), plus the monthly base fees spread evenly over the hours of the month. Daily and monthly totals match the portal's figures; individual hours use the day's average price.

Consumption data reaches the portal from Datahub in daily batches, so the latest hours are usually about a day old.

## Price settings

Open **Settings > Devices & services > Vihrea Alyenergia > Configure**. The settings follow the two invoices:

- **Electricity sales**: margin and base fee. The spot price always comes from the portal.
- **Grid transfer**: transfer price, base fee, electricity tax and security of supply fee.

The margin, base fees and transfer price are read from the portal by default. Leave them empty to use the portal values, or fill them in if your invoice differs. The form shows the current portal values.

The electricity tax and the security of supply fee are not available from the portal. They default to the 2026 rates for tax class I including VAT (2.81120 and 0.10668 c/kWh). Update them if the rates change.

Changes apply to hours imported after the change; existing history is kept.

## Updates and authentication

Data is fetched once when the integration starts or reloads, and then once every 24 hours.

The access token is kept in memory. The refresh token is stored in the Home Assistant config entry and rotated when the portal provides a replacement. If the refresh token expires or is revoked, the integration logs in again with the stored credentials.

## Breaking changes in this version

- **Cost sensors** now report the total cost of both invoices instead of the energy cost only. The energy cost is available as the `sales_energy_eur` attribute.
- **Mean price sensors** now report c/kWh instead of EUR/kWh. Home Assistant reports a unit change for their long-term statistics; fix it once in **Developer tools > Statistics** by clearing the old statistics of the two mean price sensors.

## Requirements

- Home Assistant 2025.11 or newer with custom integrations enabled
- An active Vihrea Alyenergia customer portal account
- Internet access from Home Assistant to `portal.alyenergia.fi` and its backend
