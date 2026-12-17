"""ChurchTools constants."""
from datetime import timedelta

DOMAIN = "churchtools"
CONF_URL = "url"
CONF_TOKEN = "token"
CONF_SERVICE_KEYWORD = "service_keyword"
DEFAULT_SERVICE_KEYWORD = "gottesdienst"
CONF_UPDATE_INTERVAL = "update_interval"
DEFAULT_UPDATE_INTERVAL = 15
MIN_UPDATE_INTERVAL = 5
MAX_UPDATE_INTERVAL = 60
UPDATE_INTERVAL = timedelta(minutes=DEFAULT_UPDATE_INTERVAL)
