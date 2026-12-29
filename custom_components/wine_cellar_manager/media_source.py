"""The label photos as a media source.

AI Task only takes files by media source ID (see ai_task_vision). Home
Assistant lists every media source in its media browser, so the photos can be
browsed there too.
"""
from __future__ import annotations

import mimetypes
import os
from pathlib import Path
from urllib.parse import quote

from homeassistant.components.media_player import BrowseError, MediaClass
from homeassistant.components.media_source import (
    BrowseMediaSource,
    MediaSource,
    MediaSourceItem,
    PlayMedia,
    Unresolvable,
)
from homeassistant.core import HomeAssistant

from .const import DEFAULT_TITLE, DOMAIN
from .storage import (
    ALLOWED_IMAGE_EXTENSIONS,
    LABELS_URL,
    async_get_store,
    image_file_mime,
    labels_dir,
)


async def async_get_media_source(hass: HomeAssistant) -> LabelMediaSource:
    """Set up the label photo media source."""
    return LabelMediaSource(hass)


def _list_photos(folder: str) -> list[str]:
    """The photos' file names (executor)."""
    try:
        names = os.listdir(folder)
    except FileNotFoundError:
        return []
    return sorted(
        name for name in names if Path(name).suffix.lower() in ALLOWED_IMAGE_EXTENSIONS
    )


class LabelMediaSource(MediaSource):
    """The label photos, by file name."""

    name = DEFAULT_TITLE

    def __init__(self, hass: HomeAssistant) -> None:
        super().__init__(DOMAIN)
        self.hass = hass

    async def async_resolve_media(self, item: MediaSourceItem) -> PlayMedia:
        """Return a photo's URL and file; nothing outside the folder resolves."""
        local_path = await async_get_store(self.hass).async_label_file(
            LABELS_URL + item.identifier
        )
        mime_type = local_path and await self.hass.async_add_executor_job(
            image_file_mime, local_path
        )
        if not mime_type:
            raise Unresolvable(f"No such label photo: {item.identifier}")
        return PlayMedia(
            LABELS_URL + quote(item.identifier), mime_type, path=Path(local_path)
        )

    async def async_browse_media(self, item: MediaSourceItem) -> BrowseMediaSource:
        """List the photos."""
        if item.identifier:
            raise BrowseError("Unknown item")
        names = await self.hass.async_add_executor_job(
            _list_photos, labels_dir(self.hass)
        )
        return BrowseMediaSource(
            domain=DOMAIN,
            identifier=None,
            media_class=MediaClass.APP,
            media_content_type="",
            title=DEFAULT_TITLE,
            can_play=False,
            can_expand=True,
            children_media_class=MediaClass.IMAGE,
            children=[
                BrowseMediaSource(
                    domain=DOMAIN,
                    identifier=name,
                    media_class=MediaClass.IMAGE,
                    media_content_type=mimetypes.guess_type(name)[0] or "image/jpeg",
                    title=name,
                    thumbnail=LABELS_URL + quote(name),
                    can_play=True,
                    can_expand=False,
                )
                for name in names
            ],
        )
