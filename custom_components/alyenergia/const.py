DOMAIN = "alyenergia"
CONF_USERNAME = "username"
CONF_PASSWORD = "password"
CONF_REFRESH_TOKEN = "refresh_token"
API_URL = "https://vaebackend.azurewebsites.net/trpc/"

STAT_CONSUMPTION = f"{DOMAIN}:grid_consumption"
STAT_COST = f"{DOMAIN}:grid_cost"
HISTORY_MONTHS_ON_FIRST_IMPORT = 24
DAYS_REIMPORTED_FOR_LATE_CORRECTIONS = 3

CONF_MARGIN = "margin"
CONF_SALES_BASE_FEE = "sales_base_fee"
CONF_TRANSFER_PRICE = "transfer_price"
CONF_TRANSFER_BASE_FEE = "transfer_base_fee"
CONF_ELECTRICITY_TAX = "electricity_tax"
CONF_SUPPLY_SECURITY_FEE = "supply_security_fee"

DEFAULT_ELECTRICITY_TAX_CENTS_PER_KWH = 2.81120
DEFAULT_SUPPLY_SECURITY_FEE_CENTS_PER_KWH = 0.10668
