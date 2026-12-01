from __future__ import annotations

import logging

from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ServiceValidationError

from .const import DOMAIN, SERVICE_REBUILD_READY
from .websocket_api import _loaded_entry_data

_LOGGER = logging.getLogger(__name__)

async def async_register_services(hass: HomeAssistant) -> None:
    """Register custom services for Wine Cellar Manager."""

    async def handle_rebuild_ready(call: ServiceCall) -> None:
        entry_data = _loaded_entry_data(hass)
        if entry_data is None:
            # The caller (an automation, the developer tools) sees why.
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="not_loaded"
            )

        _LOGGER.debug("Wine Cellar Manager: drinking-window data rebuild started.")
        # "ready_to_drink" and "past_peak" are worked out for today's date each
        # time the card reads the data. Saving it unchanged sends the change
        # notifications (the sensors, open cards and the
        # wine_cellar_manager_data_changed event), so whatever listens
        # refreshes. Under the store lock, like every other save.
        await entry_data["store"].async_resave()

    hass.services.async_register(
        DOMAIN,
        SERVICE_REBUILD_READY,
        handle_rebuild_ready,
    )
