"""The label photos, for users who are logged in."""
from __future__ import annotations

from http import HTTPStatus

from aiohttp import hdrs, web
from homeassistant.helpers.http import KEY_HASS, HomeAssistantView

from .storage import LABELS_URL, async_get_store, image_file_mime


class LabelView(HomeAssistantView):
    """Serves a photo to a request with the user's token, or a signed address.

    An <img> can send neither by itself: the card fetches the photos.
    """

    url = LABELS_URL + "{name}"
    name = "api:wine_cellar_manager:label"

    async def get(self, request: web.Request, name: str) -> web.StreamResponse:
        """Return the photo."""
        hass = request.app[KEY_HASS]
        local_path = await async_get_store(hass).async_label_file(LABELS_URL + name)
        mime_type = local_path and await hass.async_add_executor_job(image_file_mime, local_path)
        if not mime_type:
            return self.json_message("No such label photo.", HTTPStatus.NOT_FOUND)
        return web.FileResponse(
            local_path,
            headers={
                hdrs.CONTENT_TYPE: mime_type,
                # Kept by the user's own browser only. A photo that is turned or
                # cropped gets a new name, so a kept one is never out of date.
                hdrs.CACHE_CONTROL: "private, max-age=2678400",
            },
        )
