"""Storage layer for Wine Cellar Manager."""
from __future__ import annotations

import asyncio
import base64
import binascii
import contextlib
import logging
import math
import os
import re
import shutil
import time
import uuid
from collections.abc import Iterable
from copy import deepcopy
from datetime import UTC, date, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .climate_watch import KINDS, limits
from .const import (
    CONSUME_REASONS,
    DOMAIN,
    EVENT_DATA_CHANGED,
    LANE_BACK,
    LANE_FRONT,
    LAYOUT_SINGLE,
    LAYOUT_STAGGERED,
    PLACE_STORAGE,
    PLACES,
    SHARED_DETAILS,
    SIGNAL_DATA_CHANGED,
    STORAGE_KEY,
    STORAGE_VERSION,
    WINE_TYPES,
)
from .drinking import drink_stage

_LOGGER = logging.getLogger(__name__)


def _utcnow() -> str:
    """Return the current UTC time as an ISO-8601 string."""
    return datetime.now(UTC).isoformat(timespec="seconds")


def _revision_stamp() -> str:
    """Return an updated_at value for a change.

    Clients send the updated_at they loaded back with an edit, and the edit is
    refused when it no longer matches. Milliseconds keep two changes made in
    the same second apart.
    """
    return datetime.now(UTC).isoformat(timespec="milliseconds")


class _WineCellarStorage(Store):
    """The storage file, readable whatever storage version wrote it."""

    async def _async_migrate_func(
        self, old_major_version: int, old_minor_version: int, old_data: Any
    ) -> Any:
        # The data carries its own "version" as well, and the store upgrades
        # it when it loads (_migrate_if_needed). Without this method Home
        # Assistant refuses to load a file of another version.
        return old_data


def _remove_file_if_exists(path: str) -> None:
    """Delete a file, ignoring the case where it is already gone.

    Callers must pass a path already validated by ``_normalize_local_path``.
    """
    try:
        os.unlink(path)
    except FileNotFoundError:
        pass
    except OSError as err:
        _LOGGER.warning("Could not delete image file %s: %r", path, err)


ALLOWED_IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".gif"}

# Label photos are only shown to users who are logged in (see label_view).
LABELS_URL = "/api/wine_cellar_manager/label/"

# How older versions addressed them: in <config>/www, which Home Assistant
# serves to anyone.
_OLD_LABEL_URL = re.compile(r"^(?:/?(?:local|www)|/config/www)/wine_labels/([^/]+)$")

# Home Assistant's websocket refuses frames over 4 MiB (aiohttp's default), which
# is about 3 MiB of image once base64-encoded: a larger upload never arrives.
# The card sends photos scaled down to 2000 px, far below this.
MAX_IMAGE_BYTES = 3 * 1024 * 1024

# Far above the card's shelf stepper (24), low enough that the card can draw
# every slot.
MAX_SHELF_SLOTS = 200

# Uploads no bottle uses (an edit sheet closed without saving, a barcode scan
# that failed) are deleted once they are this old.
ORPHAN_IMAGE_MAX_AGE = 24 * 3600

# The names this integration gives the files it writes:
# <name>_<unix time>_<8 hex digits><ext>. Other files are never swept.
_UPLOAD_NAME = re.compile(r"_\d{9,}_[0-9a-f]{8}\.(?:jpe?g|png|webp|gif)$")

# The size of an ordinary bottle, which is stored as "no size given".
STANDARD_SIZE_ML = 750

# Twenty cases at once: enough for any order, few enough to undo by hand.
MAX_QUANTITY = 240

MAX_TASTE_LENGTH = 1000

# The lists of bottles still there: in a slot, and without one.
_ACTIVE_LISTS = ("bottles", "loose_bottles")

# The details that several bottles can be given at once.
BULK_DETAILS = frozenset({
    "producer", "region", "country", "varietal", "vintage", "wine_type", "price",
    "size_ml", "purchased_at", "shop", "aging_start_year", "aging_end_year",
    "peak_start_year", "peak_end_year", "rating", "notes", "serving_temp",
    "alcohol_pct", "place_note", "expected_at",
})

# What the card of version 2.5 does not send when it saves a bottle.
NEWER_DETAILS = frozenset({"peak_start_year", "peak_end_year", "size_ml", "purchased_at", "shop"})

# An address without its https://.
_WEB_ADDRESS = re.compile(r"^[a-z0-9-]+(\.[a-z0-9-]+)*\.[a-z]{2,}([/?#]|$)", re.IGNORECASE)

# For a rating that is left out, which is not the same as none.
_KEEP: Any = object()

# The fields of a journal entry that can be changed afterwards.
_JOURNAL_DETAILS = ("consumed_reason", "consumed_at", "rating", "tasting_note", "occasion")

# A cellar's climate settings: a sensor's entity ID, or a limit in °C or %.
_CLIMATE_ENTITIES = ("temperature_entity", "humidity_entity")
_CLIMATE_LIMITS = ("temperature_min", "temperature_max", "humidity_min", "humidity_max")
_SENSOR_ID = re.compile(r"^sensor\.[a-z0-9_]+$")

# A cellar color: what the card's color picker gives (#rgb to #rrggbbaa).
_CELLAR_COLOR = re.compile(r"^#[0-9a-fA-F]{3,8}$")


def labels_dir(hass: HomeAssistant) -> str:
    """The folder with the label photos, which Home Assistant itself does not serve."""
    return hass.config.path(DOMAIN, "labels")


def _is_image_name(name: str) -> bool:
    return PurePosixPath(name).suffix.lower() in ALLOWED_IMAGE_EXTENSIONS


def label_address(value: Any) -> str:
    """A photo's address, also when it is one that an older version gave out."""
    text = str(value or "").strip()
    old = _OLD_LABEL_URL.match(text)
    return LABELS_URL + old[1] if old and _is_image_name(old[1]) else text


def _is_label_url(value: str) -> bool:
    """Whether a value is the address of a label photo: a file name, no folders."""
    name = value.removeprefix(LABELS_URL)
    return name != value and "/" not in name and _is_image_name(name)


def move_old_labels(old_dir: str, new_dir: str) -> None:
    """Move the photos of older versions out of <config>/www (executor).

    A photo that is still there was not moved yet, or came back with a backup,
    so it is moved whatever the new folder holds: the names are unique. Files
    that are no photos stay where they are.
    """
    os.makedirs(new_dir, exist_ok=True)
    entries: list[os.DirEntry[str]] = []
    failed: list[OSError] = []
    try:
        entries = list(os.scandir(old_dir))
    except (FileNotFoundError, NotADirectoryError):
        return
    except OSError as err:
        failed.append(err)

    for entry in entries:
        target = os.path.join(new_dir, entry.name)
        try:
            if not _is_image_name(entry.name) or not entry.is_file(follow_symlinks=False):
                continue
            try:
                os.replace(entry.path, target)
            except OSError:
                # The folders are on different disks. Under its own name only
                # once complete, in case Home Assistant is stopped meanwhile.
                shutil.copy2(entry.path, f"{target}.part")
                os.replace(f"{target}.part", target)
                os.unlink(entry.path)
        except OSError as err:
            failed.append(err)
    if failed:
        _LOGGER.warning(
            "Could not move all label photos out of %s, where they can be opened without "
            "logging in; trying again at the next start. Errors: %s, the first one: %r",
            old_dir, len(failed), failed[0],
        )
    # Only when nothing is left in it.
    with contextlib.suppress(OSError):
        os.rmdir(old_dir)


def _safe_external_url(value: Any) -> str | None:
    """Return the URL only when it is a plain http(s) link, else None.

    Values such as ``javascript:`` or ``data:`` URLs are rejected so they can
    never be rendered into an href by the frontend card.
    """
    text = str(value or "").strip()
    if not text:
        return None
    if _WEB_ADDRESS.match(text):
        # Typed the way people write addresses: www.vivino.com/...
        text = f"https://{text}"
    if not text.lower().startswith(("http://", "https://")):
        _LOGGER.warning("Rejected non-http(s) URL: %s", text[:80])
        return None
    return text


def _detect_image_mime(data: bytes) -> str | None:
    """Return the image MIME type implied by the file's magic bytes, or None."""
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"GIF87a") or data.startswith(b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


def image_file_mime(local_path: str) -> str | None:
    """The image's MIME type, or None when it is missing or not an image (executor)."""
    try:
        with open(local_path, "rb") as f:
            return _detect_image_mime(f.read(16))
    except OSError:
        return None


def _default_data() -> dict[str, Any]:
    """Return default storage structure."""
    return {
        "version": STORAGE_VERSION,
        "cellars": [],
        "bottles": [],
        # Without a slot: kept elsewhere, or ordered.
        "loose_bottles": [],
        "consumed_bottles": [],
        "wishlist": [],
        # What the owner likes, in their own words, for recommendations.
        "taste": "",
    }


def _safe_date(value: Any) -> str:
    """The day as YYYY-MM-DD, or "" when it is none."""
    text = str(value or "").strip()[:10]
    try:
        return date.fromisoformat(text).isoformat() if text else ""
    except ValueError:
        return ""


def _day_stamp(value: Any) -> str:
    """When something was, from a day, a full time or nothing (now)."""
    text = str(value or "").strip()
    if len(text) > 10:
        try:
            return datetime.fromisoformat(text).astimezone(UTC).isoformat(timespec="seconds")
        except ValueError:
            text = text[:10]
    day = _safe_date(text)
    if not day or day == dt_util.now().date().isoformat():
        return _utcnow()
    # Noon where Home Assistant is, so that the day is the same in any
    # nearby time zone.
    noon = datetime.fromisoformat(f"{day}T12:00:00").replace(tzinfo=dt_util.get_default_time_zone())
    return noon.astimezone(UTC).isoformat(timespec="seconds")


def local_day(stamp: str) -> str:
    """The day of a stored time where Home Assistant is, or ""."""
    try:
        return dt_util.as_local(datetime.fromisoformat(stamp)).date().isoformat()
    except (ValueError, OverflowError):
        return ""


def _copy_data(data: dict[str, Any]) -> dict[str, Any]:
    """A copy that can be changed. Only cellars hold anything nested; deepcopy
    of every bottle would take 25 times as long, in the event loop."""
    return {
        key: deepcopy(value) if key == "cellars"
        else [dict(item) for item in value] if isinstance(value, list)
        else value
        for key, value in data.items()
    }


def async_get_store(hass: HomeAssistant) -> WineCellarStore:
    """Return the domain storage helper."""
    domain_data = hass.data.setdefault(DOMAIN, {})
    store = domain_data.get("store")
    if store is None:
        store = WineCellarStore(hass)
        domain_data["store"] = store
    return store


class WineCellarStore:
    """Persistent storage helper for wine cellar data."""

    def __init__(self, hass: HomeAssistant) -> None:
        """Initialize store."""
        self.hass = hass
        self._store = _WineCellarStorage(hass, STORAGE_VERSION, STORAGE_KEY)
        # Names the data as last saved, so clients can tell whether what they
        # loaded is still current (see revision). Random per store, so a
        # reload of the entry never repeats an earlier value.
        self._revision_id = uuid.uuid4().hex[:8]
        self._revision_count = 0
        # Authoritative in-memory copy. The on-disk JSON is only re-read once,
        # on first access; every later read is served from here.
        self._data: dict[str, Any] | None = None
        # Serializes read-modify-write sequences so two concurrent mutations
        # cannot each load, edit and save on top of one another.
        self._lock = asyncio.Lock()

    async def _async_ensure_loaded(self) -> dict[str, Any]:
        """Populate the in-memory cache from disk on first use.

        A read error is raised, never replaced by empty data: the next change
        would save that empty data over the file.
        """
        if self._data is not None:
            return self._data

        data = await self._store.async_load()
        if self._data is not None:
            # Another caller finished the first load while this one waited,
            # and may have saved a change since: its copy is the newer one.
            return self._data

        if not isinstance(data, dict):
            self._data = _default_data()
            return self._data

        self._data = self._normalize_data(self._migrate_if_needed(data))
        return self._data

    async def async_reread(self) -> None:
        """Read the file again, once the changes in progress are saved.

        The store outlives a reload of the entry: a second one, with its own
        lock and copy, would undo what the first one still saves.
        """
        async with self._lock:
            self._data = None
            self._revision_id = uuid.uuid4().hex[:8]
            await self._async_ensure_loaded()

    async def async_load(self) -> dict[str, Any]:
        """Return a private copy of the stored data, safe for the caller to mutate."""
        return _copy_data(await self._async_ensure_loaded())

    @property
    def revision(self) -> str:
        """An identifier that changes with every save."""
        return f"{self._revision_id}-{self._revision_count}"

    async def async_save(self, data: dict[str, Any]) -> None:
        """Persist data and refresh the in-memory cache."""
        payload = self._normalize_data(data)
        self._data = payload
        self._revision_count += 1
        await self._store.async_save(payload)
        # Sensors get the payload through the dispatcher. The bus event carries
        # no data, since the recorder writes each event's data to its database.
        async_dispatcher_send(self.hass, SIGNAL_DATA_CHANGED, payload)
        self.hass.bus.async_fire(EVENT_DATA_CHANGED)

    async def async_get_cached(self) -> dict[str, Any]:
        """Return the shared cached data. Callers must not mutate the result."""
        return await self._async_ensure_loaded()

    async def async_export_cached(self) -> dict[str, Any]:
        """Return an independent, enriched copy of the cached data."""
        return self.async_export(await self._async_ensure_loaded())

    def async_export(self, data: dict[str, Any] | None = None) -> dict[str, Any]:
        """Return normalized data for sensors and websocket consumers.

        The input is already normalized by ``async_load``/``async_save``, so this
        only deep-copies it once and layers the derived fields on top.
        """
        payload = _copy_data(data) if data is not None else _default_data()
        # The year where Home Assistant is (its time zone), not the host's.
        current_year = dt_util.now().year

        for bottle in self._iter_all_bottles(payload):
            start = bottle.get("aging_start_year")
            end = bottle.get("aging_end_year")
            bottle["ready_to_drink"] = bool(start is not None and end is not None and start <= current_year <= end)
            bottle["past_peak"] = bool(end is not None and current_year > end)
            bottle["drink_stage"] = drink_stage(bottle, current_year)
            bottle["display_origin"] = self._compute_display_origin(bottle)

        return payload

    def _normalize_data(self, data: dict[str, Any]) -> dict[str, Any]:
        result = _default_data()

        raw_cellars = data.get("cellars", [])
        raw_bottles = data.get("bottles", [])
        raw_consumed = data.get("consumed_bottles", [])
        raw_loose = data.get("loose_bottles", [])
        raw_wishes = data.get("wishlist", [])
        result["taste"] = str(data.get("taste") or "").strip()[:MAX_TASTE_LENGTH]

        if isinstance(raw_loose, list):
            result["loose_bottles"] = [
                self._normalize_loose(item) for item in raw_loose if isinstance(item, dict)
            ]
        if isinstance(raw_wishes, list):
            result["wishlist"] = [
                self._normalize_wish(item) for item in raw_wishes if isinstance(item, dict)
            ]
        if isinstance(raw_cellars, list):
            result["cellars"] = [self._normalize_cellar(item, index) for index, item in enumerate(raw_cellars) if isinstance(item, dict)]
        if isinstance(raw_bottles, list):
            result["bottles"] = [self._normalize_bottle(item) for item in raw_bottles if isinstance(item, dict)]
        if isinstance(raw_consumed, list):
            result["consumed_bottles"] = [self._normalize_bottle(item) for item in raw_consumed if isinstance(item, dict)]

        return result

    def _migrate_if_needed(self, data: dict[str, Any]) -> dict[str, Any]:
        version = self._safe_int(data.get("version")) or 1
        if version >= 2:
            return data

        result = {
            "version": 2,
            "cellars": [],
            "bottles": [],
            "consumed_bottles": [],
        }

        raw_cellars = data.get("cellars", [])
        if isinstance(raw_cellars, list):
            for idx, item in enumerate(raw_cellars):
                if not isinstance(item, dict):
                    continue
                cellar_id = str(item.get("id") or uuid.uuid4().hex)
                rows = self._safe_int(item.get("rows")) or 0
                bottles_per_row = self._safe_int(item.get("bottles_per_row")) or 0
                shelves = []
                for row_index in range(max(rows, 0)):
                    shelves.append(
                        {
                            "id": f"{cellar_id}_shelf_{row_index + 1}",
                            "name": f"Shelf {row_index + 1}",
                            "display_order": row_index,
                            "capacity_front": max(bottles_per_row, 1),
                            "capacity_back": 0,
                            "layout_mode": LAYOUT_SINGLE,
                        }
                    )

                result["cellars"].append(
                    {
                        "id": cellar_id,
                        "name": str(item.get("name") or ""),
                        "display_order": self._order_or_default(item.get("display_order"), idx),
                        "shelves": shelves,
                    }
                )

        def migrate_bottle(item: dict[str, Any]) -> dict[str, Any]:
            migrated = dict(item)
            if not migrated.get("shelf_id"):
                cellar_id = str(migrated.get("cellar_id") or "")
                row = max(1, self._safe_int(migrated.get("row")) or 1)
                migrated["shelf_id"] = f"{cellar_id}_shelf_{row}"
            migrated["lane"] = LANE_FRONT
            return self._normalize_bottle(migrated)

        raw_bottles = data.get("bottles", [])
        if isinstance(raw_bottles, list):
            result["bottles"] = [migrate_bottle(item) for item in raw_bottles if isinstance(item, dict)]

        raw_consumed = data.get("consumed_bottles", [])
        if isinstance(raw_consumed, list):
            result["consumed_bottles"] = [migrate_bottle(item) for item in raw_consumed if isinstance(item, dict)]

        return result

    def _normalize_cellar(self, item: dict[str, Any], index: int) -> dict[str, Any]:
        cellar_id = str(item.get("id") or uuid.uuid4().hex)
        raw_shelves = item.get("shelves", [])
        shelves = []
        if isinstance(raw_shelves, list):
            for shelf_index, shelf in enumerate(raw_shelves):
                if not isinstance(shelf, dict):
                    continue
                shelves.append(self._normalize_shelf(shelf, shelf_index))

        bg_color = str(item.get("bg_color") or "").strip()
        return {
            "id": cellar_id,
            "name": str(item.get("name") or ""),
            "display_order": self._order_or_default(item.get("display_order"), index),
            "shelves": shelves,
            "bg_color": bg_color if _CELLAR_COLOR.match(bg_color) else "",
            "updated_at": str(item.get("updated_at") or ""),
            **self._normalize_climate(item),
        }

    def _normalize_climate(self, item: dict[str, Any]) -> dict[str, Any]:
        """A cellar's sensors and the limits set for them (None: the default)."""
        climate: dict[str, Any] = {}
        for key in _CLIMATE_ENTITIES:
            entity_id = str(item.get(key) or "").strip().lower()
            climate[key] = entity_id if _SENSOR_ID.match(entity_id) else ""
        for key in _CLIMATE_LIMITS:
            climate[key] = self._safe_float(item.get(key))
        return climate

    def _normalize_loose(self, item: dict[str, Any]) -> dict[str, Any]:
        """A bottle without a slot."""
        place = str(item.get("place") or "")
        return self._normalize_bottle({
            **item,
            "cellar_id": "", "shelf_id": "", "lane": LANE_FRONT, "position": 1,
            "place": place if place in PLACES else PLACE_STORAGE,
        })

    def _normalize_wish(self, item: dict[str, Any]) -> dict[str, Any]:
        """A wine on the wish list."""
        bottle = self._normalize_bottle(item)
        return {
            **{
                key: bottle[key]
                for key in (
                    "id", "wine_name", "producer", "region", "country", "varietal",
                    "vintage", "wine_type", "price", "size_ml", "image_path", "barcode",
                    "saq_url", "notes", "created_at", "updated_at",
                )
            },
            "quantity": max(1, min(MAX_QUANTITY, self._safe_int(item.get("quantity")) or 1)),
            "done": bool(item.get("done")),
        }

    def _normalize_shelf(self, item: dict[str, Any], index: int) -> dict[str, Any]:
        capacity_front = self._safe_int(item.get("capacity_front"))
        capacity_back = self._safe_int(item.get("capacity_back"))
        if capacity_front is None or capacity_front < 1:
            capacity_front = 1
        if capacity_back is None or capacity_back < 0:
            capacity_back = 0

        layout_mode = str(item.get("layout_mode") or (LAYOUT_STAGGERED if capacity_back > 0 else LAYOUT_SINGLE))
        if layout_mode not in {LAYOUT_SINGLE, LAYOUT_STAGGERED}:
            layout_mode = LAYOUT_STAGGERED if capacity_back > 0 else LAYOUT_SINGLE

        if capacity_back == 0:
            layout_mode = LAYOUT_SINGLE
        elif layout_mode == LAYOUT_SINGLE:
            layout_mode = LAYOUT_STAGGERED

        return {
            "id": str(item.get("id") or uuid.uuid4().hex),
            "name": str(item.get("name") or f"Shelf {index + 1}"),
            "display_order": self._order_or_default(item.get("display_order"), index),
            "capacity_front": capacity_front,
            "capacity_back": capacity_back,
            "layout_mode": layout_mode,
        }

    def _normalize_bottle(self, item: dict[str, Any]) -> dict[str, Any]:
        wine_type = str(item.get("wine_type") or "other")
        if wine_type not in WINE_TYPES:
            wine_type = "other"

        lane = str(item.get("lane") or LANE_FRONT)
        if lane not in {LANE_FRONT, LANE_BACK}:
            lane = LANE_FRONT

        # Stars, whole or in parts: 92 of 100 points is 4.6.
        rating = self._safe_float(item.get("rating"))
        if rating is not None:
            rating = round(max(0, min(5, rating)), 2)

        size_ml = self._safe_int(item.get("size_ml"))
        if size_ml is not None and (size_ml == STANDARD_SIZE_ML or not 20 <= size_ml <= 30000):
            size_ml = None

        reason = str(item.get("consumed_reason") or "")
        place = str(item.get("place") or "")

        return {
            "id": str(item.get("id") or uuid.uuid4().hex),
            "cellar_id": str(item.get("cellar_id") or ""),
            "shelf_id": str(item.get("shelf_id") or ""),
            "lane": lane,
            "position": max(1, self._safe_int(item.get("position")) or 1),
            "wine_name": str(item.get("wine_name") or ""),
            "producer": str(item.get("producer") or ""),
            "region": str(item.get("region") or ""),
            "country": str(item.get("country") or ""),
            "varietal": str(item.get("varietal") or ""),
            "vintage": self._safe_int(item.get("vintage")),
            "wine_year": self._safe_int(item.get("wine_year")),
            "wine_type": wine_type,
            "price": self._safe_float(item.get("price")),
            "image_path": label_address(item.get("image_path")),
            "barcode": str(item.get("barcode") or ""),
            "saq_url": _safe_external_url(item.get("saq_url")),
            "aging_start_year": self._safe_int(item.get("aging_start_year")),
            "aging_end_year": self._safe_int(item.get("aging_end_year")),
            # The best years inside that window, when they are known.
            "peak_start_year": self._safe_int(item.get("peak_start_year")),
            "peak_end_year": self._safe_int(item.get("peak_end_year")),
            "size_ml": size_ml,
            "purchased_at": _safe_date(item.get("purchased_at")),
            "shop": str(item.get("shop") or ""),
            # For a bottle without a slot (cellar_id is ""): where it is.
            "place": place if place in PLACES and not item.get("cellar_id") else "",
            "place_note": str(item.get("place_note") or ""),
            "expected_at": _safe_date(item.get("expected_at")),
            "rating": rating,
            "notes": str(item.get("notes") or ""),
            "created_at": str(item.get("created_at") or _utcnow()),
            "updated_at": str(item.get("updated_at") or _utcnow()),
            "consumed_at": str(item.get("consumed_at") or ""),
            "serving_temp": self._safe_float(item.get("serving_temp")),
            "alcohol_pct": self._safe_float(item.get("alcohol_pct")),
            "original_bottle_id": str(item.get("original_bottle_id") or ""),
            # The journal: why it left, and how it was.
            "consumed_reason": reason if reason in CONSUME_REASONS else "",
            "tasting_note": str(item.get("tasting_note") or ""),
            "occasion": str(item.get("occasion") or ""),
            # What it was rated before that, for putting it back: 0 for not at
            # all, None in entries that do not say.
            "rating_before": self._safe_float(item.get("rating_before")),
            # The name of its cellar, once that is deleted.
            "cellar_name": str(item.get("cellar_name") or ""),
            # Whether its label photo was already turned upright and cropped,
            # or found to need neither (see the card's Clean-Up tool).
            "label_checked": bool(item.get("label_checked")),
        }

    def _order_or_default(self, value: Any, default: int) -> int:
        # 0 is a valid order (first position); only a missing or invalid value
        # falls back to the item's index.
        order = self._safe_int(value)
        return default if order is None else order

    def _safe_int(self, value: Any) -> int | None:
        if value in (None, ""):
            return None
        try:
            return int(value)
        except (TypeError, ValueError, OverflowError):
            return None

    def _safe_float(self, value: Any) -> float | None:
        if value in (None, ""):
            return None
        try:
            number = float(value)
        except (TypeError, ValueError, OverflowError):
            return None
        return number if math.isfinite(number) else None

    def _compute_display_origin(self, bottle: dict[str, Any]) -> str:
        country = str(bottle.get("country") or "").strip().lower()
        region = str(bottle.get("region") or "").strip()
        varietal = str(bottle.get("varietal") or "").strip()

        if country == "france" and region:
            return region
        if varietal:
            return varietal
        if region:
            return region
        return ""

    def _find_cellar(self, data: dict[str, Any], cellar_id: str) -> dict[str, Any] | None:
        for cellar in data["cellars"]:
            if cellar.get("id") == cellar_id:
                return cellar
        return None

    def _find_shelf(self, data: dict[str, Any], cellar_id: str, shelf_id: str) -> dict[str, Any] | None:
        cellar = self._find_cellar(data, cellar_id)
        if not cellar:
            return None
        for shelf in cellar.get("shelves", []):
            if shelf.get("id") == shelf_id:
                return shelf
        return None

    def _validate_slot_available(
        self,
        data: dict[str, Any],
        *,
        bottle_id: str | None,
        cellar_id: str,
        shelf_id: str,
        lane: str,
        position: int,
    ) -> None:
        shelf = self._find_shelf(data, cellar_id, shelf_id)
        if not shelf:
            raise ValueError("Shelf not found")

        if lane == LANE_FRONT:
            if position < 1 or position > int(shelf.get("capacity_front", 0) or 0):
                raise ValueError("Front position is out of range")
        elif lane == LANE_BACK:
            if int(shelf.get("capacity_back", 0) or 0) < 1:
                raise ValueError("This shelf has no back lane")
            if position < 1 or position > int(shelf.get("capacity_back", 0) or 0):
                raise ValueError("Back position is out of range")
        else:
            raise ValueError("Invalid lane")

        for bottle in data["bottles"]:
            if bottle_id and bottle.get("id") == bottle_id:
                continue
            if (
                bottle.get("cellar_id") == cellar_id
                and bottle.get("shelf_id") == shelf_id
                and bottle.get("lane") == lane
                and int(bottle.get("position", 0) or 0) == int(position)
            ):
                raise ValueError("Target slot is already occupied")

    def _labels_base_dir(self) -> Path:
        """Return the only directory this integration may read or delete images in."""
        return Path(labels_dir(self.hass)).resolve()

    def _normalize_local_path(self, image_path: str) -> str:
        """Return the file behind a label photo's address (executor).

        Returns "" for anything that is not in the labels directory, so that
        callers can never be tricked into touching other files, with ".." or
        a link.
        """
        value = label_address(image_path)
        if not value.startswith(LABELS_URL):
            return ""

        try:
            base_dir = self._labels_base_dir()
            resolved = (base_dir / value[len(LABELS_URL):]).resolve()
        except (OSError, ValueError):
            return ""

        if base_dir not in resolved.parents:
            _LOGGER.warning("Rejected image path outside the labels directory: %s", value)
            return ""

        return str(resolved)

    def _iter_all_bottles(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        """Every bottle there is or was, in any list."""
        return [b for name in (*_ACTIVE_LISTS, "consumed_bottles") for b in data.get(name, [])]

    def _iter_photo_owners(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        """Everything with a label photo: the bottles, and the wines wished for."""
        return self._iter_all_bottles(data) + list(data.get("wishlist", []))

    def _find_active(self, data: dict[str, Any], bottle_id: str | None) -> tuple[str, int]:
        """The list and index of a bottle that is still there; ("", -1) when it is not."""
        if bottle_id:
            for name in _ACTIVE_LISTS:
                for index, bottle in enumerate(data[name]):
                    if bottle.get("id") == bottle_id:
                        return name, index
        return "", -1

    def _free_slots(self, data: dict[str, Any], cellar: dict[str, Any]) -> list[dict[str, Any]]:
        """The free slots of a cellar in the order the card fills them: shelf by shelf, front row first."""
        taken = {
            (b["shelf_id"], b["lane"], b["position"])
            for b in data["bottles"]
            if b["cellar_id"] == cellar["id"]
        }
        shelves = sorted(cellar["shelves"], key=lambda shelf: shelf["display_order"])
        return [
            {"cellar_id": cellar["id"], "shelf_id": shelf["id"], "lane": lane, "position": position}
            for shelf in shelves
            for lane in (LANE_FRONT, LANE_BACK)
            for position in range(1, shelf[f"capacity_{lane}"] + 1)
            if (shelf["id"], lane, position) not in taken
        ]

    def _find_shared_image(
        self,
        data: dict[str, Any],
        wine_name: str,
        producer: str,
        vintage: int | None,
        exclude_id: str,
    ) -> str:
        """Return the label image an identical wine uses.

        Identical means the same name, producer and vintage: each vintage has
        its own label, so a 2005's photo never stands in for a 2020.
        """
        name = str(wine_name).strip().lower()
        maker = str(producer).strip().lower()
        year = self._safe_int(vintage)
        for bottle in self._iter_all_bottles(data):
            if str(bottle.get("id")) == exclude_id:
                continue
            image = str(bottle.get("image_path") or "").strip()
            if (
                image.startswith(LABELS_URL)
                and str(bottle.get("wine_name") or "").strip().lower() == name
                and str(bottle.get("producer") or "").strip().lower() == maker
                and self._safe_int(bottle.get("vintage")) == year
            ):
                return image
        return ""

    def _is_image_referenced_elsewhere(
        self,
        data: dict[str, Any],
        *,
        image_path: str,
        exclude_ids: set[str] | None = None,
    ) -> bool:
        normalized_target = str(image_path or "").strip()
        if not normalized_target:
            return False

        exclude_ids = exclude_ids or set()

        for bottle in self._iter_photo_owners(data):
            bottle_id = str(bottle.get("id") or "")
            if bottle_id in exclude_ids:
                continue
            candidate = str(bottle.get("image_path") or "").strip()
            if candidate and candidate == normalized_target:
                return True

        return False

    def _delete_label_files(self, image_paths: Iterable[str]) -> None:
        """Delete label images; runs in the executor.

        Resolving a path reads the disk, so it is never done in the event loop.
        _normalize_local_path refuses anything outside the labels directory.
        """
        for image_path in image_paths:
            if local_path := self._normalize_local_path(image_path):
                _remove_file_if_exists(local_path)

    async def async_label_file(self, image_path: str) -> str:
        """Return the file behind a label URL, or "" if outside the labels dir."""
        return await self.hass.async_add_executor_job(
            self._normalize_local_path, image_path
        )

    async def _async_delete_image_if_unreferenced(
        self,
        data: dict[str, Any],
        *,
        image_path: str,
        exclude_ids: set[str] | None = None,
    ) -> None:
        """Delete an image file when no remaining bottle references it."""
        normalized_target = str(image_path or "").strip()
        if not normalized_target:
            return

        if self._is_image_referenced_elsewhere(
            data,
            image_path=normalized_target,
            exclude_ids=exclude_ids,
        ):
            return

        await self.hass.async_add_executor_job(
            self._delete_label_files, [normalized_target]
        )

    async def async_delete_image(self, image_path: str) -> None:
        """Delete a label photo."""
        normalized_target = str(image_path or "").strip()
        if not normalized_target:
            return

        await self.hass.async_add_executor_job(
            self._delete_label_files, [normalized_target]
        )

    async def async_remove_orphan_images(self) -> int:
        """Delete uploads no bottle uses once they are a day old; return how many.

        A photo uploaded from an edit sheet that is then closed, or a barcode
        scan whose analysis failed, is otherwise kept forever.
        """
        async with self._lock:
            data = await self._async_ensure_loaded()
            # Compared by file name, which keeps a file whenever in doubt.
            in_use = {
                PurePosixPath(str(b.get("image_path") or "").strip()).name
                for b in self._iter_photo_owners(data)
            }
            return await self.hass.async_add_executor_job(
                self._remove_orphan_images, in_use, time.time() - ORPHAN_IMAGE_MAX_AGE
            )

    def _remove_orphan_images(self, in_use: set[str], cutoff: float) -> int:
        """Delete this integration's unused uploads older than cutoff (executor)."""
        try:
            entries = list(os.scandir(self._labels_base_dir()))
        except FileNotFoundError:
            return 0

        removed = 0
        for entry in entries:
            if entry.name in in_use or not _UPLOAD_NAME.search(entry.name):
                continue
            try:
                # A file deleted meanwhile (a save replacing its photo) is
                # skipped; it must not end the sweep.
                if (
                    not entry.is_file(follow_symlinks=False)
                    or entry.stat(follow_symlinks=False).st_mtime > cutoff
                ):
                    continue
            except OSError:
                continue
            _remove_file_if_exists(entry.path)
            removed += 1
        return removed

    async def async_resave(self) -> None:
        """Save the data unchanged, which sends the change notifications."""
        async with self._lock:
            await self.async_save(await self.async_load())

    # ------------------------------------------------------------------
    # Public mutating API.
    #
    # Each of these takes the store lock and delegates to the matching
    # ``*_unlocked`` implementation, so that a load/modify/save sequence is
    # never interleaved with another one.
    # ------------------------------------------------------------------

    async def async_save_cellar(
        self,
        cellar_id: str | None,
        name: str,
        shelves: list,
        display_order: int = 0,
        bg_color: str = "",
        expected_updated_at: str | None = None,
        climate: dict[str, Any] | None = None,
    ) -> str:
        """Create or update a cellar.

        climate: its sensors and limits; None keeps what it had.
        expected_updated_at: the cellar's updated_at as the client loaded it;
        when given and the cellar changed since, nothing is saved.
        """
        async with self._lock:
            return await self._async_save_cellar_unlocked(
                cellar_id,
                name,
                shelves,
                display_order=display_order,
                bg_color=bg_color,
                expected_updated_at=expected_updated_at,
                climate=climate,
            )

    async def async_reorder_cellars(self, display_orders: dict[str, int]) -> None:
        """Set the display order of several cellars in one change.

        Only the order changes, so a reorder never carries a stale copy of a
        cellar's name or shelves. Cellars deleted meanwhile are skipped.
        """
        async with self._lock:
            data = await self.async_load()
            stamp = _revision_stamp()
            for cellar in data["cellars"]:
                if (order := display_orders.get(str(cellar.get("id")))) is not None:
                    cellar["display_order"] = int(order)
                    cellar["updated_at"] = stamp
            await self.async_save(data)

    async def async_delete_cellar(self, cellar_id: str) -> None:
        """Delete a cellar and the bottles in it."""
        async with self._lock:
            await self._async_delete_cellar_unlocked(cellar_id)

    async def async_save_bottle(self, **kwargs: Any) -> str:
        """Create or update a bottle."""
        async with self._lock:
            return await self._async_save_bottle_unlocked(**kwargs)

    async def async_delete_bottle(self, bottle_id: str) -> None:
        """Delete a bottle permanently."""
        async with self._lock:
            await self._async_delete_bottles_unlocked({bottle_id})

    async def async_consume_bottle(self, bottle_id: str, **journal: Any) -> str:
        """Move a bottle to the journal; return the id of its entry there."""
        return (await self.async_consume_bottles([bottle_id], **journal))[0]

    async def async_consume_bottles(self, bottle_ids: list[str], **journal: Any) -> list[str]:
        """Move bottles to the journal, all or none; return the ids of their entries."""
        async with self._lock:
            return await self._async_consume_bottles_unlocked(bottle_ids, **journal)

    async def async_restore_consumed_bottle(
        self, consumed_id: str, without_slot: bool = False
    ) -> str:
        """Put a consumed bottle back in the slot it was taken from.

        without_slot: put it with the bottles outside a cellar instead.
        """
        async with self._lock:
            return await self._async_restore_consumed_bottle_unlocked(consumed_id, without_slot)

    async def async_update_consumed(self, consumed_id: str, changes: dict[str, Any]) -> None:
        """Change what the journal says about a bottle."""
        if unknown := set(changes) - set(_JOURNAL_DETAILS):
            raise ValueError(f"Cannot change {', '.join(sorted(unknown))}")
        async with self._lock:
            data = await self.async_load()
            for index, bottle in enumerate(data["consumed_bottles"]):
                if bottle.get("id") != consumed_id:
                    continue
                updated = {**bottle, **changes, "updated_at": _revision_stamp()}
                if "consumed_at" in changes:
                    day = _safe_date(changes["consumed_at"])
                    # The same day keeps its time of day.
                    if not day or day == local_day(bottle["consumed_at"]):
                        updated["consumed_at"] = bottle["consumed_at"]
                    else:
                        updated["consumed_at"] = _day_stamp(day)
                data["consumed_bottles"][index] = self._normalize_bottle(updated)
                await self.async_save(data)
                return
            raise ValueError("Consumed bottle not found")

    async def async_update_bottles(self, bottle_ids: list[str], changes: dict[str, Any]) -> int:
        """Give several bottles the same details; return how many changed."""
        if unknown := set(changes) - BULK_DETAILS:
            raise ValueError(f"Cannot change {', '.join(sorted(unknown))}")
        async with self._lock:
            data = await self.async_load()
            count = 0
            for name in _ACTIVE_LISTS:
                for index, bottle in enumerate(data[name]):
                    if bottle["id"] not in bottle_ids:
                        continue
                    updated = self._normalize_bottle({**bottle, **changes})
                    if updated == bottle:
                        continue
                    self._check_window(updated)
                    updated["updated_at"] = _revision_stamp()
                    data[name][index] = updated
                    count += 1
            if count:
                await self.async_save(data)
            return count

    async def async_move_bottles(
        self,
        bottle_ids: list[str],
        cellar_id: str,
        shelf_id: str = "",
        place: str = "",
        place_note: str | None = None,
        expected_at: str | None = None,
    ) -> int:
        """Move bottles to the next free slots of a cellar, or of one of its shelves.

        All or none. Without a cellar, they become bottles without a slot:
        place, place_note and expected_at then say where they are. Returns how
        many moved: those already in that cellar stay where they are.
        """
        async with self._lock:
            data = await self.async_load()
            wanted = dict.fromkeys(bottle_ids)
            found = {b["id"]: b for name in _ACTIVE_LISTS for b in data[name] if b["id"] in wanted}
            if len(found) != len(wanted):
                raise ValueError("Bottle not found")
            moving = [
                found[bottle_id]
                for bottle_id in wanted
                if not cellar_id
                or found[bottle_id]["cellar_id"] != cellar_id
                or (shelf_id and found[bottle_id]["shelf_id"] != shelf_id)
            ]
            slots: list[dict[str, Any]] = [{"cellar_id": ""}] * len(moving)
            if cellar_id:
                cellar = self._find_cellar(data, cellar_id)
                if cellar is None:
                    raise ValueError("Cellar not found")
                if shelf_id and self._find_shelf(data, cellar_id, shelf_id) is None:
                    raise ValueError("Shelf not found")
                slots = [
                    slot for slot in self._free_slots(data, cellar)
                    if not shelf_id or slot["shelf_id"] == shelf_id
                ]
                if len(slots) < len(moving):
                    raise ValueError("Not enough free slots")
            if not moving:
                return 0
            ids = {bottle["id"] for bottle in moving}
            for name in _ACTIVE_LISTS:
                data[name] = [b for b in data[name] if b["id"] not in ids]
            for bottle, slot in zip(moving, slots, strict=False):
                self._place(data, {
                    **bottle,
                    **slot,
                    **({"place": place} if place else {}),
                    **({"place_note": place_note} if place_note is not None else {}),
                    **({"expected_at": expected_at} if expected_at is not None else {}),
                    "updated_at": _revision_stamp(),
                })
            await self.async_save(data)
            return len(moving)

    async def async_delete_bottles(self, bottle_ids: list[str]) -> int:
        """Delete bottles, or journal entries, for good; return how many."""
        async with self._lock:
            return await self._async_delete_bottles_unlocked(set(bottle_ids))

    async def async_save_wish(self, wish_id: str | None, changes: dict[str, Any]) -> str:
        """Add a wine to the wish list, or change one there; return its id."""
        async with self._lock:
            data = await self.async_load()
            stamp = _revision_stamp()
            image = str(changes.get("image_path") or "").strip()
            if wish_id:
                index = next(
                    (i for i, wish in enumerate(data["wishlist"]) if wish["id"] == wish_id), None
                )
                if index is None:
                    raise ValueError("This wine is no longer on the wish list")
                old = data["wishlist"][index]
            else:
                wish_id = uuid.uuid4().hex
                index = len(data["wishlist"])
                old = {"id": wish_id, "created_at": _utcnow(), "wine_type": "unset"}
                data["wishlist"].append(old)
            if image and image != old.get("image_path") and not _is_label_url(image):
                raise ValueError("Invalid label image")
            wish = self._normalize_wish({**old, **changes, "id": wish_id, "updated_at": stamp})
            wish["wine_name"] = wish["wine_name"].strip()
            if not wish["wine_name"]:
                raise ValueError("Wine name is required")
            wish["saq_url"] = _safe_external_url(wish["saq_url"])
            data["wishlist"][index] = wish
            await self.async_save(data)
            return wish_id

    async def async_delete_wishes(self, wish_ids: list[str]) -> None:
        """Take wines off the wish list. Their photos go with the daily sweep."""
        async with self._lock:
            data = await self.async_load()
            data["wishlist"] = [w for w in data["wishlist"] if w["id"] not in wish_ids]
            await self.async_save(data)

    async def async_save_taste(self, taste: str) -> None:
        """Remember what the owner likes, for recommendations."""
        async with self._lock:
            data = await self.async_load()
            data["taste"] = taste
            await self.async_save(data)

    async def async_add_bottles(
        self, wines: list[dict[str, Any]], cellar_id: str = "", strict: bool = False
    ) -> dict[str, Any]:
        """Add bottles, journal entries and wishes in one save.

        Each wine is a set of fields with a "list": bottles (or loose_bottles),
        consumed_bottles or wishlist. With a cellar, bottles go to its free
        slots in order; those that no longer fit, and all without a cellar, are
        kept without a slot. strict: add none when they do not all fit. Returns
        how many went where, and their "ids".
        """
        async with self._lock:
            data = await self.async_load()
            slots: list[dict[str, Any]] = []
            if cellar_id:
                cellar = self._find_cellar(data, cellar_id)
                if cellar is None:
                    raise ValueError("Cellar not found")
                slots = self._free_slots(data, cellar)
                if strict and len(slots) < len(wines):
                    raise ValueError("Not enough free slots")
            counts: dict[str, Any] = dict.fromkeys(
                ("bottles", "loose_bottles", "consumed_bottles", "wishlist"), 0
            )
            counts["ids"] = []
            taken = {item["id"] for name in (*_ACTIVE_LISTS, "consumed_bottles", "wishlist") for item in data[name]}
            taken |= {entry["original_bottle_id"] for entry in data["consumed_bottles"]}
            for wine in wines:
                target = wine.get("list") or "loose_bottles"
                if not str(wine.get("wine_name") or "").strip():
                    raise ValueError("Wine name is required")
                self._check_window(wine)
                # A file of this card has ids. Kept, they tell what is already
                # here when the same file is read again.
                item_id = str(wine.get("id") or "")
                if item_id in taken or not re.fullmatch(r"[\w-]{1,64}", item_id, re.ASCII):
                    item_id = uuid.uuid4().hex
                taken.add(item_id)
                item = {
                    "wine_type": "unset",
                    **{key: value for key, value in wine.items() if key != "list"},
                    "id": item_id,
                    "created_at": _day_stamp(wine.get("created_at")),
                    "updated_at": _revision_stamp(),
                    # A file can hold any address; only photos kept here are shown.
                    "image_path": "",
                    "saq_url": _safe_external_url(wine.get("saq_url")),
                }
                if target == "wishlist":
                    data["wishlist"].append(self._normalize_wish(item))
                elif target == "consumed_bottles":
                    item["cellar_id"] = ""
                    item["consumed_at"] = _day_stamp(item.get("consumed_at"))
                    data["consumed_bottles"].append(self._normalize_bottle(item))
                else:
                    ordered = item.get("place") == "ordered"
                    slot = slots.pop(0) if slots and not ordered else {"cellar_id": ""}
                    target = self._place(data, {**item, **slot})
                counts[target] += 1
                counts["ids"].append(item["id"])
            await self.async_save(data)
            return counts

    async def async_replace_label_images(self, photos: dict[str, str]) -> int:
        """Replace label photos in every bottle using them; see the unlocked variant."""
        async with self._lock:
            return await self._async_replace_label_images_unlocked(photos)

    async def async_move_bottle(self, **kwargs: Any) -> None:
        """Move a bottle to another slot."""
        async with self._lock:
            await self._async_move_bottle_unlocked(**kwargs)

    async def async_swap_bottles(self, **kwargs: Any) -> None:
        """Swap the physical locations of two bottles."""
        async with self._lock:
            await self._async_swap_bottles_unlocked(**kwargs)

    async def _async_save_cellar_unlocked(
        self,
        cellar_id: str | None,
        name: str,
        shelves: list,
        display_order: int = 0,
        bg_color: str = "",
        expected_updated_at: str | None = None,
        climate: dict[str, Any] | None = None,
    ) -> str:
        """Create or update a cellar."""
        name = str(name or "").strip()
        if not name:
            raise ValueError("Cellar name is required")
        bg_color = str(bg_color or "").strip()
        if bg_color and not _CELLAR_COLOR.match(bg_color):
            raise ValueError("Invalid cellar color")

        climate = self._normalize_climate(climate) if climate is not None else {}
        for kind in KINDS:
            low, high = limits(climate, kind)
            if low >= high:
                raise ValueError("The lower limit must be below the upper one")

        data = await self.async_load()
        cellars = data["cellars"]
        stamp = _revision_stamp()

        normalized_shelves = []
        for index, shelf in enumerate(shelves):
            if not isinstance(shelf, dict):
                raise ValueError("Each shelf must be an object")
            normalized_shelves.append(self._normalize_shelf(shelf, index))

        # Bottles find their shelf by id, so two shelves must never share one.
        shelf_ids = [shelf["id"] for shelf in normalized_shelves]
        if len(shelf_ids) != len(set(shelf_ids)):
            raise ValueError("Shelf ids must be unique")
        if any(
            max(shelf["capacity_front"], shelf["capacity_back"]) > MAX_SHELF_SLOTS
            for shelf in normalized_shelves
        ):
            raise ValueError(f"A shelf lane holds at most {MAX_SHELF_SLOTS} bottles")

        if cellar_id:
            for cellar in cellars:
                if cellar.get("id") == cellar_id:
                    if (
                        expected_updated_at is not None
                        and str(cellar.get("updated_at") or "") != expected_updated_at
                    ):
                        # Changed on another device since this client loaded
                        # it: saving would undo that change.
                        raise ValueError("This cellar was changed elsewhere")
                    existing_ids = {str(item.get("id")) for item in cellar.get("shelves", [])}
                    new_ids = {str(item.get("id")) for item in normalized_shelves}
                    removed_ids = existing_ids - new_ids

                    for bottle in data["bottles"]:
                        if bottle.get("cellar_id") == cellar_id and bottle.get("shelf_id") in removed_ids:
                            raise ValueError("Cannot remove a shelf that still contains bottles")

                    for bottle in data["bottles"]:
                        if bottle.get("cellar_id") != cellar_id:
                            continue
                        shelf = next((s for s in normalized_shelves if s.get("id") == bottle.get("shelf_id")), None)
                        if not shelf:
                            continue
                        if bottle.get("lane") == LANE_FRONT and int(bottle.get("position", 0) or 0) > int(shelf.get("capacity_front", 0) or 0):
                            raise ValueError("Cannot shrink front capacity below existing bottle positions")
                        if bottle.get("lane") == LANE_BACK:
                            if int(shelf.get("capacity_back", 0) or 0) < 1:
                                raise ValueError("Cannot remove back lane while bottles are stored there")
                            if int(bottle.get("position", 0) or 0) > int(shelf.get("capacity_back", 0) or 0):
                                raise ValueError("Cannot shrink back capacity below existing bottle positions")

                    cellar["name"] = name
                    cellar["shelves"] = normalized_shelves
                    cellar["display_order"] = int(display_order)
                    cellar["bg_color"] = bg_color
                    cellar.update(climate)
                    cellar["updated_at"] = stamp
                    await self.async_save(data)
                    return cellar_id

        if expected_updated_at is not None:
            # The client edited a cellar that has since been deleted.
            raise ValueError("Cellar not found")
        new_id = cellar_id or uuid.uuid4().hex
        cellars.append(
            {
                "id": new_id,
                "name": name,
                "shelves": normalized_shelves,
                "display_order": int(display_order),
                "bg_color": bg_color,
                "updated_at": stamp,
                **climate,
            }
        )
        await self.async_save(data)
        return new_id

    async def _async_delete_cellar_unlocked(self, cellar_id: str) -> None:
        """Delete a cellar and the bottles in it, cleaning unreferenced images.

        The journal keeps the bottles drunk from it, and its name for them.
        """
        data = await self.async_load()

        image_paths = {
            str(b.get("image_path") or "").strip()
            for b in data["bottles"]
            if b.get("cellar_id") == cellar_id and str(b.get("image_path") or "").strip()
        }
        cellar = self._find_cellar(data, cellar_id)
        for bottle in data["consumed_bottles"]:
            if cellar and bottle.get("cellar_id") == cellar_id:
                bottle["cellar_name"] = cellar["name"]

        data["cellars"] = [c for c in data["cellars"] if c.get("id") != cellar_id]
        data["bottles"] = [b for b in data["bottles"] if b.get("cellar_id") != cellar_id]

        # One scan of the bottles left, not one per image: a big cellar has
        # thousands of each, and this runs in the event loop.
        still_used = {
            str(b.get("image_path") or "").strip() for b in self._iter_photo_owners(data)
        }
        if unused := image_paths - still_used:
            await self.hass.async_add_executor_job(self._delete_label_files, unused)

        await self.async_save(data)

    async def _async_save_bottle_unlocked(
        self,
        *,
        bottle_id: str | None,
        wine_name: str,
        cellar_id: str = "",
        shelf_id: str = "",
        lane: str = LANE_FRONT,
        position: int = 1,
        producer: str = "",
        vintage: int | None = None,
        region: str = "",
        country: str = "",
        varietal: str = "",
        wine_year: int | None = None,
        wine_type: str = "other",
        price: float | int | None = None,
        serving_temp: float | int | None = None,
        alcohol_pct: float | int | None = None,
        image_path: str = "",
        barcode: str = "",
        saq_url: str | None = None,
        aging_start_year: int | None = None,
        aging_end_year: int | None = None,
        peak_start_year: int | None = None,
        peak_end_year: int | None = None,
        size_ml: int | None = None,
        purchased_at: str = "",
        shop: str = "",
        place: str = "",
        place_note: str = "",
        expected_at: str = "",
        quantity: int = 1,
        keep: Iterable[str] = (),
        rating: float | int | None = None,
        notes: str = "",
        expected_updated_at: str | None = None,
        label_checked: bool | None = None,
        same_photo: bool = False,
        same_wine: dict[str, list[str]] | None = None,
    ) -> str:
        """Create or update a bottle.

        expected_updated_at: the bottle's updated_at as the client loaded it;
        when given and the bottle changed since, nothing is saved.
        label_checked: whether the photo was turned upright and cropped (or
        needs neither); None keeps what is known about an unchanged photo.
        same_photo: the new image is the bottle's old photo, turned or cropped,
        so the bottles sharing that photo get it too.
        same_wine: other bottles to give this one's details; see _share_details.
        cellar_id: "" for a bottle without a slot; place, place_note and
        expected_at then say where it is, and quantity how many to add.
        keep: details of an existing bottle that the client knows nothing about.
        """
        wine_name = str(wine_name or "").strip()
        if not wine_name:
            raise ValueError("Wine name is required")
        data = await self.async_load()
        list_name, index = self._find_active(data, bottle_id)
        existing = data[list_name][index] if list_name else None
        if bottle_id and existing is None:
            # Drunk or deleted since the client loaded it (another tab or
            # device): saving must not bring it back.
            raise ValueError("Bottle not found")
        if (
            existing is not None
            and expected_updated_at is not None
            and str(existing.get("updated_at") or "") != expected_updated_at
        ):
            # Changed on another device (moved, say) since this client loaded
            # it: the client's copy would undo that change.
            raise ValueError("This bottle was changed elsewhere")
        if cellar_id:
            self._validate_slot_available(
                data,
                bottle_id=bottle_id,
                cellar_id=cellar_id,
                shelf_id=shelf_id,
                lane=lane,
                position=int(position),
            )
        if not 1 <= quantity <= MAX_QUANTITY:
            raise ValueError(f"Add at most {MAX_QUANTITY} bottles at once")
        # Before the photo is renamed: a refused save must leave it where it is.
        window = {
            "aging_start_year": aging_start_year, "aging_end_year": aging_end_year,
            "peak_start_year": peak_start_year, "peak_end_year": peak_end_year,
        }
        self._check_window({key: year for key, year in window.items() if key not in keep})

        current_image_path = str(image_path or "").strip()
        previous_image_path = ""
        existing_bottle_id = bottle_id or ""

        if existing is not None:
            previous_image_path = str(existing.get("image_path") or "").strip()

        # A label photo is one of this integration's uploads. Anything else
        # (another site's URL, a "javascript:" link) would be fetched by every
        # viewer's browser; a bottle keeps a value it already had, though.
        if (
            current_image_path
            and current_image_path != previous_image_path
            and not _is_label_url(current_image_path)
        ):
            raise ValueError("Invalid label image")

        # Shared label images. Only a newly uploaded photo is handled: an
        # unchanged one, or one another bottle already uses, is kept as is,
        # so editing or merging bottles never renames or replaces a file.
        if (
            wine_name
            and current_image_path.startswith(LABELS_URL)
            and current_image_path != previous_image_path
            and not self._is_image_referenced_elsewhere(
                data, image_path=current_image_path, exclude_ids={existing_bottle_id}
            )
        ):
            current_local_path = await self.async_label_file(current_image_path)
            # A bottle getting its first photo takes the one an identical wine
            # already uses; a bottle replacing its photo keeps the new one.
            shared_path = (
                ""
                if previous_image_path
                else self._find_shared_image(
                    data, wine_name, producer, vintage, existing_bottle_id
                )
            )
            if shared_path:
                if current_local_path:
                    await self.hass.async_add_executor_job(
                        _remove_file_if_exists, current_local_path
                    )
                _LOGGER.debug("Reusing the shared label image of '%s'", wine_name)
                image_path = shared_path
                label_checked = any(
                    b.get("label_checked")
                    for b in self._iter_all_bottles(data)
                    if b.get("image_path") == shared_path
                )
            elif current_local_path:
                # Name the file after the wine.
                clean_wine_name = "".join(
                    c for c in wine_name if c.isalnum() or c in (" ", "_", "-")
                ).strip()[:60]
                clean_wine_name = clean_wine_name.replace(" ", "_") or "vin"
                ext = os.path.splitext(current_local_path)[1].lower() or ".jpg"
                new_filename = f"{clean_wine_name}_{int(time.time())}_{uuid.uuid4().hex[:8]}{ext}"
                new_local_path = os.path.join(
                    labels_dir(self.hass), new_filename
                )

                def _rename() -> bool:
                    if not os.path.exists(current_local_path):
                        return False
                    os.rename(current_local_path, new_local_path)
                    return True

                try:
                    if await self.hass.async_add_executor_job(_rename):
                        image_path = f"{LABELS_URL}{new_filename}"
                except OSError as err:
                    _LOGGER.error("Could not rename the label image: %r", err)

        if label_checked is None:
            label_checked = (
                existing is not None
                and str(image_path or "").strip() == previous_image_path
                and bool(existing.get("label_checked"))
            )

        payload = {
            "id": bottle_id or uuid.uuid4().hex,
            "cellar_id": cellar_id,
            "shelf_id": shelf_id,
            "lane": lane,
            "position": int(position),
            "wine_name": wine_name,
            "producer": producer,
            "vintage": vintage,
            "region": region,
            "country": country,
            "varietal": varietal,
            "wine_year": wine_year,
            "wine_type": wine_type,
            "price": float(price) if price is not None else None,
            "serving_temp": float(serving_temp) if serving_temp is not None else None,
            "alcohol_pct": float(alcohol_pct) if alcohol_pct is not None else None,
            "image_path": image_path,
            "barcode": barcode,
            "saq_url": _safe_external_url(saq_url),
            "aging_start_year": aging_start_year,
            "aging_end_year": aging_end_year,
            "peak_start_year": peak_start_year,
            "peak_end_year": peak_end_year,
            "size_ml": size_ml,
            "purchased_at": purchased_at,
            "shop": shop,
            "place": place,
            "place_note": place_note,
            "expected_at": expected_at,
            "rating": rating,
            "notes": notes,
            "label_checked": bool(image_path) and label_checked,
            "created_at": _utcnow(),
            "updated_at": _revision_stamp(),
        }

        if existing is not None:
            payload |= {key: existing[key] for key in keep}
            try:
                self._check_window(payload)
            except ValueError:
                if not {"peak_start_year", "peak_end_year"} <= set(keep):
                    raise
                # The window was moved without knowing of the best years in it.
                payload |= {"peak_start_year": None, "peak_end_year": None}
        self._check_window(payload)

        if existing is not None:
            payload["created_at"] = existing.get("created_at") or _utcnow()
            if wine_year is None:
                # Not sent by the card: keep what the bottle had.
                payload["wine_year"] = existing.get("wine_year")
            del data[list_name][index]
            saved = data[self._place(data, payload, index if list_name == "bottles" else None)]
            saved_bottle = next(b for b in saved if b["id"] == payload["id"])

            new_image_path = str(payload.get("image_path") or "").strip()
            if previous_image_path and previous_image_path != new_image_path:
                if same_photo and new_image_path:
                    self._swap_label_images(data, {previous_image_path: new_image_path})
                await self._async_delete_image_if_unreferenced(
                    data,
                    image_path=previous_image_path,
                    exclude_ids={existing_bottle_id},
                )
        else:
            for _ in range(1 if cellar_id else quantity):
                saved_bottle = data[self._place(data, payload)][-1]
                payload["id"] = uuid.uuid4().hex
            payload["id"] = saved_bottle["id"]

        if same_wine:
            self._share_details(data, saved_bottle, **same_wine)
        await self.async_save(data)
        return payload["id"]

    def _place(self, data: dict[str, Any], bottle: dict[str, Any], index: int | None = None) -> str:
        """Add a bottle to the list it belongs in, by whether it has a slot; return which."""
        if bottle.get("cellar_id"):
            # What only a bottle elsewhere has.
            item = self._normalize_bottle({**bottle, "place": "", "place_note": "", "expected_at": ""})
            data["bottles"].insert(len(data["bottles"]) if index is None else index, item)
            return "bottles"
        data["loose_bottles"].append(self._normalize_loose(bottle))
        return "loose_bottles"

    def _check_window(self, bottle: dict[str, Any]) -> None:
        """Refuse years that contradict each other."""
        years = [
            bottle.get(key)
            for key in ("aging_start_year", "peak_start_year", "peak_end_year", "aging_end_year")
        ]
        known = [year for year in years if year is not None]
        if known != sorted(known):
            raise ValueError("The drinking window's years are not in order")

    def _share_details(
        self,
        data: dict[str, Any],
        source: dict[str, Any],
        bottle_ids: list[str],
        fill: list[str],
        replace: list[str],
    ) -> None:
        """Copy details of a bottle to other bottles of the same wine.

        fill: the SHARED_DETAILS to add where a bottle has none; replace: those
        to copy whatever a bottle has. A detail the source lacks is not copied.
        """

        def _fields(detail: str) -> tuple[str, ...]:
            if detail == "window":
                return ("aging_start_year", "aging_end_year", "peak_start_year", "peak_end_year")
            return (detail,)

        def _is_empty(bottle: dict[str, Any], detail: str) -> bool:
            return all(bottle.get(field) in (None, "", "unset") for field in _fields(detail))

        for bottles, index in [
            (data[name], index) for name in _ACTIVE_LISTS for index in range(len(data[name]))
        ]:
            bottle = bottles[index]
            if bottle["id"] not in bottle_ids or bottle["id"] == source["id"]:
                continue
            changed = dict(bottle)
            for detail in SHARED_DETAILS:
                if _is_empty(source, detail) or not (
                    detail in replace
                    or (
                        detail in fill
                        and _is_empty(bottle, detail)
                        and (detail != "window" or changed["vintage"] == source["vintage"])
                    )
                ):
                    continue
                changed.update({field: source[field] for field in _fields(detail)})
                if detail == "image_path":
                    changed["label_checked"] = source["label_checked"]
            if changed != bottle:
                changed["updated_at"] = _revision_stamp()
                bottles[index] = self._normalize_bottle(changed)

    def _swap_label_images(self, data: dict[str, Any], photos: dict[str, str]) -> int:
        """Give the bottles using these photos the new ones; return how many photos changed.

        A photo whose new one is "" or itself is only marked as checked.
        """
        swapped: set[str] = set()
        for bottle in self._iter_photo_owners(data):
            old = str(bottle.get("image_path") or "").strip()
            if not old or old not in photos:
                continue
            bottle["label_checked"] = True
            if (new := photos[old]) and new != old:
                bottle["image_path"] = new
                # An edit sheet open elsewhere still has the old photo.
                bottle["updated_at"] = _revision_stamp()
                swapped.add(old)
        return len(swapped)

    async def _async_replace_label_images_unlocked(self, photos: dict[str, str]) -> int:
        """Replace label photos with turned and cropped versions of them.

        photos maps the address in use to the new one, or to "" for a photo
        that stays as it is. The replaced files are kept for a day, so that
        this can be undone the same way. Returns how many were replaced.
        """
        new_paths = {new for old, new in photos.items() if new and new != old}
        if not all(_is_label_url(new) for new in new_paths):
            raise ValueError("Invalid label image")

        def _missing() -> bool:
            return not all(
                (path := self._normalize_local_path(new)) and os.path.isfile(path)
                for new in new_paths
            )

        if new_paths and await self.hass.async_add_executor_job(_missing):
            raise ValueError("Label image not found")

        data = await self.async_load()
        count = self._swap_label_images(data, photos)

        def _restart_clock() -> None:
            # The sweep of unused photos goes by the age of the file.
            for old, new in photos.items():
                if new and new != old and (path := self._normalize_local_path(old)):
                    try:
                        os.utime(path)
                    except OSError:
                        continue

        await self.hass.async_add_executor_job(_restart_clock)
        await self.async_save(data)
        return count

    async def _async_delete_bottles_unlocked(self, bottle_ids: set[str]) -> int:
        """Delete bottles from every list they are in, cleaning unreferenced images."""
        data = await self.async_load()
        targets = [b for b in self._iter_all_bottles(data) if b.get("id") in bottle_ids]
        if not targets:
            return 0

        for name in (*_ACTIVE_LISTS, "consumed_bottles"):
            data[name] = [b for b in data[name] if b.get("id") not in bottle_ids]

        for image_path in {str(b.get("image_path") or "").strip() for b in targets} - {""}:
            await self._async_delete_image_if_unreferenced(data, image_path=image_path)

        await self.async_save(data)
        return len(targets)

    async def _async_consume_bottles_unlocked(
        self,
        bottle_ids: list[str],
        *,
        reason: str = "drank",
        rating: float | int | None = _KEEP,
        tasting_note: str = "",
        occasion: str = "",
        consumed_at: str = "",
    ) -> list[str]:
        """Move bottles to the journal. A rating left out keeps the bottle's own."""
        if reason not in CONSUME_REASONS:
            raise ValueError("Unknown reason")
        data = await self.async_load()
        entry_ids = []
        for bottle_id in dict.fromkeys(bottle_ids):
            list_name, index = self._find_active(data, bottle_id)
            if not list_name:
                raise ValueError("Bottle not found")
            bottle = data[list_name].pop(index)
            entry = self._normalize_bottle({
                **bottle,
                "original_bottle_id": bottle_id,
                "id": uuid.uuid4().hex,
                "consumed_at": _day_stamp(consumed_at),
                "consumed_reason": reason,
                "tasting_note": tasting_note.strip(),
                "occasion": occasion.strip(),
                "rating": bottle["rating"] if rating is _KEEP else rating,
                "rating_before": bottle["rating"] or 0,
                "updated_at": _revision_stamp(),
            })
            data["consumed_bottles"].append(entry)
            entry_ids.append(entry["id"])

        await self.async_save(data)
        return entry_ids

    async def _async_restore_consumed_bottle_unlocked(
        self, consumed_id: str, without_slot: bool
    ) -> str:
        """Move a journal entry back to the bottles (undo of consume).

        The bottle returns to the slot it left, which must still be free, with
        its original id when no bottle has taken that id since, and keeps
        everything else it had (created_at, label photo, notes).
        """
        data = await self.async_load()
        index = next(
            (i for i, b in enumerate(data["consumed_bottles"]) if b.get("id") == consumed_id), None
        )
        if index is None:
            raise ValueError("Consumed bottle not found")
        record = dict(data["consumed_bottles"][index])
        if without_slot:
            record["cellar_id"] = ""

        if record["cellar_id"]:
            self._validate_slot_available(
                data,
                bottle_id=None,
                cellar_id=record["cellar_id"],
                shelf_id=record["shelf_id"],
                lane=record["lane"],
                position=record["position"],
            )

        original_id = str(record.get("original_bottle_id") or "")
        if original_id and not self._find_active(data, original_id)[0]:
            record["id"] = original_id
        if record["rating_before"] is not None:
            record["rating"] = record["rating_before"] or None
        record.update(
            rating_before=None, consumed_at="", original_bottle_id="", consumed_reason="", tasting_note="",
            occasion="", cellar_name="", updated_at=_revision_stamp(),
        )

        del data["consumed_bottles"][index]
        self._place(data, record)

        await self.async_save(data)
        return record["id"]

    async def _async_move_bottle_unlocked(
        self,
        *,
        bottle_id: str,
        cellar_id: str,
        shelf_id: str,
        lane: str,
        position: int,
    ) -> None:
        """Move a bottle to another slot."""
        data = await self.async_load()
        list_name, index = self._find_active(data, bottle_id)
        if not list_name:
            raise ValueError("Bottle not found")
        self._validate_slot_available(
            data,
            bottle_id=bottle_id,
            cellar_id=cellar_id,
            shelf_id=shelf_id,
            lane=lane,
            position=int(position),
        )
        bottle = data[list_name].pop(index)
        self._place(data, {
            **bottle,
            "cellar_id": cellar_id,
            "shelf_id": shelf_id,
            "lane": lane,
            "position": int(position),
            "updated_at": _revision_stamp(),
        }, index if list_name == "bottles" else None)
        await self.async_save(data)

    async def _async_swap_bottles_unlocked(
        self,
        *,
        source_id: str,
        dest_id: str,
    ) -> None:
        """Swap the physical locations of two bottles atomically."""
        if source_id == dest_id:
            raise ValueError("Cannot swap a bottle with itself")

        data = await self.async_load()

        source_bottle = None
        dest_bottle = None

        for bottle in data["bottles"]:
            if bottle.get("id") == source_id:
                source_bottle = bottle
            elif bottle.get("id") == dest_id:
                dest_bottle = bottle

        if not source_bottle or not dest_bottle:
            raise ValueError("One or both bottles to swap were not found")

        # Exchange the two locations in the working copy.
        s_cellar, s_shelf, s_lane, s_pos = (
            source_bottle["cellar_id"],
            source_bottle["shelf_id"],
            source_bottle["lane"],
            source_bottle["position"],
        )

        source_bottle["cellar_id"] = dest_bottle["cellar_id"]
        source_bottle["shelf_id"] = dest_bottle["shelf_id"]
        source_bottle["lane"] = dest_bottle["lane"]
        source_bottle["position"] = dest_bottle["position"]
        source_bottle["updated_at"] = _revision_stamp()

        dest_bottle["cellar_id"] = s_cellar
        dest_bottle["shelf_id"] = s_shelf
        dest_bottle["lane"] = s_lane
        dest_bottle["position"] = s_pos
        dest_bottle["updated_at"] = _revision_stamp()

        # Normalize both and save them in a single write.
        for index, b in enumerate(data["bottles"]):
            if b.get("id") == source_id:
                data["bottles"][index] = self._normalize_bottle(source_bottle)
            elif b.get("id") == dest_id:
                data["bottles"][index] = self._normalize_bottle(dest_bottle)

        await self.async_save(data)

    async def async_upload_label_image(self, filename: str, data_base64: str) -> str:
        """Decode base64 image data and save it securely to the local filesystem."""

        def _decode() -> bytes:
            # Decoding a few megabytes is CPU work: done here, not in the loop.
            try:
                return base64.b64decode(data_base64, validate=True)
            except (binascii.Error, ValueError) as err:
                raise ValueError("Uploaded data is not valid base64") from err

        return await self.async_store_label_image(
            filename, await self.hass.async_add_executor_job(_decode)
        )

    async def async_store_label_image(self, filename: str, image_bytes: bytes) -> str:
        """Save an image among the label photos; return its address."""
        upload_dir = labels_dir(self.hass)

        clean_filename = "".join(
            c for c in filename if c.isalnum() or c in (".", "_", "-")
        ).strip()
        if not clean_filename:
            clean_filename = "uploaded_label.jpg"

        name_part, ext_part = os.path.splitext(clean_filename)
        # Only ever write known image extensions into a folder that is served,
        # so an upload can never become a served .html/.js/.svg payload.
        ext_part = ext_part.lower()
        if ext_part not in ALLOWED_IMAGE_EXTENSIONS:
            ext_part = ".jpg"
        if not name_part:
            name_part = "uploaded_label"

        unique_filename = f"{name_part}_{int(time.time())}_{uuid.uuid4().hex[:8]}{ext_part}"
        target_path = os.path.join(upload_dir, unique_filename)

        def _sync_write_image() -> str:
            if not image_bytes:
                raise ValueError("Uploaded image is empty")

            if len(image_bytes) > MAX_IMAGE_BYTES:
                raise ValueError(
                    f"Image is too large ({len(image_bytes) // 1024} KB); "
                    f"the limit is {MAX_IMAGE_BYTES // 1024} KB"
                )

            detected = _detect_image_mime(image_bytes)
            if detected is None:
                raise ValueError("Uploaded file is not a recognized image")

            os.makedirs(upload_dir, exist_ok=True)
            with open(target_path, "wb") as handle:
                handle.write(image_bytes)
            return detected

        try:
            detected = await self.hass.async_add_executor_job(_sync_write_image)
        except OSError as err:
            # The path stays in the log; the card only gets a plain message.
            _LOGGER.error("Failed to write image %s: %s", target_path, err)
            raise ValueError("Could not save the image") from err

        _LOGGER.debug("Saved label image to %s (%s)", target_path, detected)
        return f"{LABELS_URL}{unique_filename}"
