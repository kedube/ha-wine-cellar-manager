"""Storage layer for Wine Cellar Manager."""
from __future__ import annotations

import asyncio
import base64
import binascii
import logging
import os
import re
import time
import uuid
from collections.abc import Iterable
from copy import deepcopy
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any

from homeassistant.core import HomeAssistant
from homeassistant.helpers.dispatcher import async_dispatcher_send
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    DOMAIN,
    EVENT_DATA_CHANGED,
    LANE_BACK,
    LANE_FRONT,
    LAYOUT_SINGLE,
    LAYOUT_STAGGERED,
    SHARED_DETAILS,
    SIGNAL_DATA_CHANGED,
    STORAGE_KEY,
    STORAGE_VERSION,
    WINE_TYPES,
)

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

LABELS_URL = "/local/wine_labels/"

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

# A cellar color: what the card's color picker gives (#rgb to #rrggbbaa).
_CELLAR_COLOR = re.compile(r"^#[0-9a-fA-F]{3,8}$")


def _is_label_url(value: str) -> bool:
    """Whether a value is a photo under /local/wine_labels/ (no "..")."""
    return value.startswith(LABELS_URL) and ".." not in PurePosixPath(value).parts


def _safe_external_url(value: Any) -> str | None:
    """Return the URL only when it is a plain http(s) link, else None.

    Values such as ``javascript:`` or ``data:`` URLs are rejected so they can
    never be rendered into an href by the frontend card.
    """
    text = str(value or "").strip()
    if not text:
        return None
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


def _default_data() -> dict[str, Any]:
    """Return default storage structure."""
    return {
        "version": STORAGE_VERSION,
        "cellars": [],
        "bottles": [],
        "consumed_bottles": [],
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

    async def async_load(self) -> dict[str, Any]:
        """Return a private copy of the stored data, safe for the caller to mutate."""
        data = await self._async_ensure_loaded()
        return deepcopy(data)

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
        payload = deepcopy(data) if data is not None else _default_data()
        payload.setdefault("bottles", [])
        payload.setdefault("consumed_bottles", [])
        payload.setdefault("cellars", [])

        # The year where Home Assistant is (its time zone), not the host's.
        current_year = dt_util.now().year

        for bottle in payload["bottles"]:
            start = bottle.get("aging_start_year")
            end = bottle.get("aging_end_year")
            bottle["ready_to_drink"] = bool(start is not None and end is not None and start <= current_year <= end)
            bottle["past_peak"] = bool(end is not None and current_year > end)
            bottle["display_origin"] = self._compute_display_origin(bottle)

        for bottle in payload["consumed_bottles"]:
            start = bottle.get("aging_start_year")
            end = bottle.get("aging_end_year")
            bottle["ready_to_drink"] = bool(start is not None and end is not None and start <= current_year <= end)
            bottle["past_peak"] = bool(end is not None and current_year > end)
            bottle["display_origin"] = self._compute_display_origin(bottle)

        return payload

    def _normalize_data(self, data: dict[str, Any]) -> dict[str, Any]:
        result = _default_data()

        raw_cellars = data.get("cellars", [])
        raw_bottles = data.get("bottles", [])
        raw_consumed = data.get("consumed_bottles", [])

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

        rating = self._safe_int(item.get("rating"))
        if rating is not None:
            rating = max(0, min(5, rating))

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
            "image_path": str(item.get("image_path") or ""),
            "barcode": str(item.get("barcode") or ""),
            "saq_url": _safe_external_url(item.get("saq_url")),
            "aging_start_year": self._safe_int(item.get("aging_start_year")),
            "aging_end_year": self._safe_int(item.get("aging_end_year")),
            "rating": rating,
            "notes": str(item.get("notes") or ""),
            "created_at": str(item.get("created_at") or _utcnow()),
            "updated_at": str(item.get("updated_at") or _utcnow()),
            "consumed_at": str(item.get("consumed_at") or ""),
            "serving_temp": self._safe_float(item.get("serving_temp")),
            "alcohol_pct": self._safe_float(item.get("alcohol_pct")),
            "original_bottle_id": str(item.get("original_bottle_id") or ""),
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
            return float(value)
        except (TypeError, ValueError, OverflowError):
            return None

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
        return Path(self.hass.config.path("www", "wine_labels")).resolve()

    def _normalize_local_path(self, image_path: str) -> str:
        """Resolve an HA-style local path to a filesystem path inside the labels dir.

        Returns "" for anything that escapes the labels directory, so that callers
        can never be tricked into touching arbitrary files via "..".
        """
        value = str(image_path or "").strip()
        if not value:
            return ""

        www_root = Path(self.hass.config.path("www"))

        if value.startswith("/local/"):
            candidate = www_root / value[len("/local/"):]
        elif value.startswith("local/"):
            candidate = www_root / value[len("local/"):]
        elif value.startswith("/www/"):
            candidate = Path(self.hass.config.path()) / value[len("/"):]
        elif value.startswith("www/"):
            candidate = Path(self.hass.config.path()) / value
        elif value.startswith("/config/www/"):
            candidate = Path(value)
        else:
            return ""

        try:
            resolved = candidate.resolve()
            base_dir = self._labels_base_dir()
        except (OSError, ValueError):
            return ""

        # Reject traversal: the path must live inside <config>/www/wine_labels.
        if resolved != base_dir and base_dir not in resolved.parents:
            _LOGGER.warning(
                "Rejected image path outside the wine_labels directory: %s", value
            )
            return ""

        return str(resolved)

    def _iter_all_bottles(self, data: dict[str, Any]) -> list[dict[str, Any]]:
        return list(data.get("bottles", [])) + list(data.get("consumed_bottles", []))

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

        for bottle in self._iter_all_bottles(data):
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
        """Delete an image stored under /local/wine_labels."""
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
                for b in self._iter_all_bottles(data)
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
    ) -> str:
        """Create or update a cellar.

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
        """Delete a cellar and everything stored in it."""
        async with self._lock:
            await self._async_delete_cellar_unlocked(cellar_id)

    async def async_save_bottle(self, **kwargs: Any) -> str:
        """Create or update a bottle."""
        async with self._lock:
            return await self._async_save_bottle_unlocked(**kwargs)

    async def async_delete_bottle(self, bottle_id: str) -> None:
        """Delete a bottle permanently."""
        async with self._lock:
            await self._async_delete_bottle_unlocked(bottle_id)

    async def async_consume_bottle(self, bottle_id: str) -> str:
        """Move an active bottle to the consumed history."""
        async with self._lock:
            return await self._async_consume_bottle_unlocked(bottle_id)

    async def async_restore_consumed_bottle(self, consumed_id: str) -> str:
        """Put a consumed bottle back in the slot it was taken from."""
        async with self._lock:
            return await self._async_restore_consumed_bottle_unlocked(consumed_id)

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
    ) -> str:
        """Create or update a cellar."""
        name = str(name or "").strip()
        if not name:
            raise ValueError("Cellar name is required")
        bg_color = str(bg_color or "").strip()
        if bg_color and not _CELLAR_COLOR.match(bg_color):
            raise ValueError("Invalid cellar color")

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
            }
        )
        await self.async_save(data)
        return new_id

    async def _async_delete_cellar_unlocked(self, cellar_id: str) -> None:
        """Delete a cellar and its active/consumed bottles, cleaning unreferenced images."""
        data = await self.async_load()

        cellar_bottles = [
            b for b in self._iter_all_bottles(data)
            if b.get("cellar_id") == cellar_id
        ]
        image_paths = {
            str(b.get("image_path") or "").strip()
            for b in cellar_bottles
            if str(b.get("image_path") or "").strip()
        }

        data["cellars"] = [c for c in data["cellars"] if c.get("id") != cellar_id]
        data["bottles"] = [b for b in data["bottles"] if b.get("cellar_id") != cellar_id]
        data["consumed_bottles"] = [b for b in data["consumed_bottles"] if b.get("cellar_id") != cellar_id]

        # One scan of the bottles left, not one per image: a big cellar has
        # thousands of each, and this runs in the event loop.
        still_used = {
            str(b.get("image_path") or "").strip() for b in self._iter_all_bottles(data)
        }
        if unused := image_paths - still_used:
            await self.hass.async_add_executor_job(self._delete_label_files, unused)

        await self.async_save(data)

    async def _async_save_bottle_unlocked(
        self,
        *,
        bottle_id: str | None,
        cellar_id: str,
        shelf_id: str,
        lane: str,
        position: int,
        wine_name: str,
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
        rating: int | None = None,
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
        """
        wine_name = str(wine_name or "").strip()
        if not wine_name:
            raise ValueError("Wine name is required")
        data = await self.async_load()
        existing = (
            next((b for b in data["bottles"] if b.get("id") == bottle_id), None)
            if bottle_id
            else None
        )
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
        self._validate_slot_available(
            data,
            bottle_id=bottle_id,
            cellar_id=cellar_id,
            shelf_id=shelf_id,
            lane=lane,
            position=int(position),
        )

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
                    self.hass.config.path("www", "wine_labels"), new_filename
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
            "rating": rating,
            "notes": notes,
            "label_checked": bool(image_path) and label_checked,
            "created_at": _utcnow(),
            "updated_at": _revision_stamp(),
        }

        if bottle_id:
            for index, bottle in enumerate(data["bottles"]):
                if bottle.get("id") == bottle_id:
                    payload["created_at"] = bottle.get("created_at") or _utcnow()
                    payload["updated_at"] = _revision_stamp()
                    if wine_year is None:
                        # Not sent by the card: keep what the bottle had.
                        payload["wine_year"] = bottle.get("wine_year")
                    data["bottles"][index] = self._normalize_bottle(payload)

                    new_image_path = str(payload.get("image_path") or "").strip()
                    if previous_image_path and previous_image_path != new_image_path:
                        if same_photo and new_image_path:
                            self._swap_label_images(data, {previous_image_path: new_image_path})
                        await self._async_delete_image_if_unreferenced(
                            data,
                            image_path=previous_image_path,
                            exclude_ids={existing_bottle_id},
                        )

                    if same_wine:
                        self._share_details(data, data["bottles"][index], **same_wine)
                    await self.async_save(data)
                    return payload["id"]

        data["bottles"].append(self._normalize_bottle(payload))
        if same_wine:
            self._share_details(data, data["bottles"][-1], **same_wine)
        await self.async_save(data)
        return payload["id"]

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
            return ("aging_start_year", "aging_end_year") if detail == "window" else (detail,)

        def _is_empty(bottle: dict[str, Any], detail: str) -> bool:
            return all(bottle.get(name) in (None, "", "unset") for name in _fields(detail))

        for index, bottle in enumerate(data["bottles"]):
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
                changed.update({name: source[name] for name in _fields(detail)})
                if detail == "image_path":
                    changed["label_checked"] = source["label_checked"]
            if changed != bottle:
                changed["updated_at"] = _revision_stamp()
                data["bottles"][index] = self._normalize_bottle(changed)

    def _swap_label_images(self, data: dict[str, Any], photos: dict[str, str]) -> int:
        """Give the bottles using these photos the new ones; return how many photos changed.

        A photo whose new one is "" or itself is only marked as checked.
        """
        swapped: set[str] = set()
        for bottle in self._iter_all_bottles(data):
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

    async def _async_delete_bottle_unlocked(self, bottle_id: str) -> None:
        """Delete a bottle permanently from active and consumed records, cleaning unreferenced images."""
        data = await self.async_load()

        target = None
        for bottle in self._iter_all_bottles(data):
            if bottle.get("id") == bottle_id:
                target = bottle
                break

        image_path = str(target.get("image_path") or "").strip() if target else ""

        data["bottles"] = [b for b in data["bottles"] if b.get("id") != bottle_id]
        data["consumed_bottles"] = [b for b in data["consumed_bottles"] if b.get("id") != bottle_id]

        if image_path:
            await self._async_delete_image_if_unreferenced(
                data,
                image_path=image_path,
                exclude_ids={bottle_id},
            )

        await self.async_save(data)

    async def _async_consume_bottle_unlocked(self, bottle_id: str) -> str:
        """Move active bottle to consumed history."""
        data = await self.async_load()
        bottles = data["bottles"]
        consumed = data["consumed_bottles"]

        source = None
        source_index = None
        for index, bottle in enumerate(bottles):
            if bottle.get("id") == bottle_id:
                source = dict(bottle)
                source_index = index
                break

        if source is None or source_index is None:
            raise ValueError("Bottle not found")

        source["original_bottle_id"] = source.get("id")
        source["id"] = uuid.uuid4().hex
        source["consumed_at"] = _utcnow()

        consumed.append(self._normalize_bottle(source))
        del bottles[source_index]

        await self.async_save(data)
        return source["id"]

    async def _async_restore_consumed_bottle_unlocked(self, consumed_id: str) -> str:
        """Move a consumed record back to the active bottles (undo of consume).

        The bottle returns to the slot it left, with its original id when no
        active bottle has taken that id since, and keeps everything else it
        had (created_at, label photo, notes). The slot must still be free.
        """
        data = await self.async_load()
        consumed = data["consumed_bottles"]

        record = None
        record_index = None
        for index, bottle in enumerate(consumed):
            if bottle.get("id") == consumed_id:
                record = dict(bottle)
                record_index = index
                break

        if record is None or record_index is None:
            raise ValueError("Consumed bottle not found")

        self._validate_slot_available(
            data,
            bottle_id=None,
            cellar_id=str(record.get("cellar_id") or ""),
            shelf_id=str(record.get("shelf_id") or ""),
            lane=str(record.get("lane") or LANE_FRONT),
            position=int(record.get("position", 0) or 0),
        )

        original_id = str(record.get("original_bottle_id") or "")
        active_ids = {bottle.get("id") for bottle in data["bottles"]}
        if original_id and original_id not in active_ids:
            record["id"] = original_id
        record["consumed_at"] = ""
        record["original_bottle_id"] = ""
        record["updated_at"] = _revision_stamp()

        del consumed[record_index]
        data["bottles"].append(self._normalize_bottle(record))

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

        for index, bottle in enumerate(data["bottles"]):
            if bottle.get("id") != bottle_id:
                continue

            self._validate_slot_available(
                data,
                bottle_id=bottle_id,
                cellar_id=cellar_id,
                shelf_id=shelf_id,
                lane=lane,
                position=int(position),
            )

            updated = dict(bottle)
            updated["cellar_id"] = cellar_id
            updated["shelf_id"] = shelf_id
            updated["lane"] = lane
            updated["position"] = int(position)
            updated["updated_at"] = _revision_stamp()

            data["bottles"][index] = self._normalize_bottle(updated)
            await self.async_save(data)
            return

        raise ValueError("Bottle not found")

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
        upload_dir = self.hass.config.path("www", "wine_labels")

        clean_filename = "".join(
            c for c in filename if c.isalnum() or c in (".", "_", "-")
        ).strip()
        if not clean_filename:
            clean_filename = "uploaded_label.jpg"

        name_part, ext_part = os.path.splitext(clean_filename)
        # Only ever write known image extensions into the web-served www/ tree,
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
