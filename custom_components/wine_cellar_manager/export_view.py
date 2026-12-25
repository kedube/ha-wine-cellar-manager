"""The wine list as a CSV file to download."""
from __future__ import annotations

from aiohttp import web
from homeassistant.helpers.http import KEY_HASS, HomeAssistantView
from homeassistant.util import dt as dt_util

from .const import EXPORT_URL
from .transfer import export_csv
from .websocket_api import _loaded_entry_data


class ExportView(HomeAssistantView):
    """Serves the file to anyone who may see the cellar.

    The card opens it through a signed address, so that a browser, or the
    Home Assistant app, can save it as a file.
    """

    url = EXPORT_URL
    name = "api:wine_cellar_manager:export"

    async def get(self, request: web.Request) -> web.Response:
        """Return the file."""
        hass = request.app[KEY_HASS]
        if (entry_data := _loaded_entry_data(hass)) is None:
            return self.json_message("Wine Cellar Manager is not loaded.", 404)
        data = await entry_data["store"].async_get_cached()
        # The data is replaced, never changed, by a save: safe to read there.
        text = await hass.async_add_executor_job(export_csv, data, hass.config.currency)
        return web.Response(
            body=text.encode("utf-8"),
            content_type="text/csv",
            charset="utf-8",
            headers={
                "Content-Disposition": f'attachment; filename="wine-cellar-{dt_util.now():%Y-%m-%d}.csv"',
                "Cache-Control": "no-store",
            },
        )
