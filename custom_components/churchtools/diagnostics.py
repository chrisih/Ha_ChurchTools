"""Export only predefined status codes, counts and synchronization times."""


async def async_get_config_entry_diagnostics(hass, entry):
    # Never include entry.data, URL, token, IDs, event names or raw API responses.
    return entry.runtime_data.diagnostic_snapshot()
