from enum import Enum

DOMAIN = "aquahawk_meters"

CONF_HOSTNAME = "hostname"
CONF_ACCOUNT_NUMBER = "account_number"
CONF_USERNAME = "username"
CONF_BILLING_START_DAY = "billing_start_day"
# trunk-ignore(bandit/B105)
CONF_PASSWORD = "password"


class Period(Enum):
    PERIOD_THIS_YEAR = "this_year"
    PERIOD_TODAY = "today"


ATTR_YEAR_TOTAL_GALLONS = "year_total_gallons"
ATTR_TODAY_TOTAL_GALLONS = "today_total_gallons"
