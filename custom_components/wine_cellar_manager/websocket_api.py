"""Websockets API for Wine Cellar Manager."""
from __future__ import annotations

import logging
import re
from pathlib import PurePosixPath
from types import ModuleType
from typing import Any

import voluptuous as vol
from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.components import websocket_api
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.importlib import async_import_module
from homeassistant.util import dt as dt_util

from . import transfer
from .const import (
    CONSUME_REASONS,
    DOMAIN,
    OPTION_AI_TASK_ENTITY,
    OPTION_GEMINI_API_KEY,
    OPTION_PICTURE_SEARCH,
    PLACES,
    SHARED_DETAILS,
    SIGNAL_DATA_CHANGED,
    WINE_TYPES,
    WS_TYPE_CONSUME_BOTTLE,
    WS_TYPE_CONSUME_BOTTLES,
    WS_TYPE_DELETE_BOTTLE,
    WS_TYPE_DELETE_BOTTLES,
    WS_TYPE_DELETE_CELLAR,
    WS_TYPE_DELETE_WISH,
    WS_TYPE_FIND_LABEL_PICTURES,
    WS_TYPE_GET_DATA,
    WS_TYPE_IMPORT,
    WS_TYPE_MOVE_BOTTLE,
    WS_TYPE_MOVE_BOTTLES,
    WS_TYPE_RECOMMEND,
    WS_TYPE_REORDER_CELLARS,
    WS_TYPE_REPLACE_LABEL_IMAGES,
    WS_TYPE_RESTORE_BOTTLE,
    WS_TYPE_SAVE_BOTTLE,
    WS_TYPE_SAVE_CELLAR,
    WS_TYPE_SAVE_TASTE,
    WS_TYPE_SAVE_WISH,
    WS_TYPE_SUBSCRIBE,
    WS_TYPE_SWAP_BOTTLES,
    WS_TYPE_UNIFIED_ANALYZE,
    WS_TYPE_UPDATE_BOTTLES,
    WS_TYPE_UPDATE_CONSUMED,
    WS_TYPE_UPLOAD_LABEL_IMAGE,
)
from .picture_search import async_find_pictures
from .recommend import MEALS, async_recommend
from .storage import NEWER_DETAILS, WineCellarStore, label_address

_LOGGER = logging.getLogger(__name__)


_NUMBER = vol.Any(float, int, None)

# A label photo. A card that is still open since before an update sends the
# address that version used.
_PHOTO = vol.All(str, label_address)

# What the journal keeps about a bottle that leaves.
_JOURNAL_SCHEMA = {
    vol.Optional("reason", default="drank"): vol.In(CONSUME_REASONS),
    vol.Optional("rating"): _NUMBER,
    vol.Optional("tasting_note", default=""): str,
    vol.Optional("occasion", default=""): str,
    vol.Optional("consumed_at", default=""): str,
}


def _journal(msg: dict[str, Any]) -> dict[str, Any]:
    return {str(key): msg[key] for key in _JOURNAL_SCHEMA if key in msg}


def _safe_str(val: Any) -> str:
    """Safely convert a value to string."""
    if val is None:
        return ""
    return str(val)


def _safe_int(val: Any) -> int | None:
    """Safely convert a value to integer."""
    if val is None or val == "":
        return None
    try:
        return int(val)
    except (ValueError, TypeError):
        return None


def _safe_float(val: Any) -> float | None:
    """Safely convert a value to float."""
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (ValueError, TypeError):
        return None


def _loaded_entry_data(hass: HomeAssistant) -> dict[str, Any] | None:
    """Return the loaded entry's data ({"store", "entry", ...}), or None."""
    domain_data = hass.data.get(DOMAIN, {})
    for entry in hass.config_entries.async_entries(DOMAIN):
        if entry_data := domain_data.get(entry.entry_id):
            return entry_data
    return None


def _can_write(connection: websocket_api.ActiveConnection) -> bool:
    """Whether the user may change the cellar (not a read-only user)."""
    return connection.user.permissions.access_all_entities(POLICY_CONTROL)


def _get_store(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> WineCellarStore | None:
    """Return the loaded entry's store, or answer the message with an error.

    Every command but reading the data changes something, so read-only users
    get an error for those.
    """
    if msg["type"] != WS_TYPE_GET_DATA and not _can_write(connection):
        connection.send_error(
            msg["id"], "unauthorized", "Read-only users cannot change the cellar."
        )
        return None
    if entry_data := _loaded_entry_data(hass):
        return entry_data["store"]
    connection.send_error(msg["id"], "no_entry", "Wine Cellar Manager is not loaded.")
    return None


def _send_failure(
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
    code: str,
    err: Exception,
) -> None:
    """Answer a failed command.

    A ValueError carries a message meant for the user (the card translates the
    known ones). Anything else is a bug or an I/O error: it goes to the log,
    and the card gets a plain message instead of paths or internals.
    """
    if isinstance(err, ValueError):
        connection.send_error(msg["id"], code, str(err))
        return
    _LOGGER.error("%s failed", msg["type"], exc_info=err)
    connection.send_error(
        msg["id"], code, "Unexpected error; see the Home Assistant log for details."
    )


# What an AI sometimes answers instead of the exact type names.
_WINE_TYPE_ALIASES = {"rose": "rosé", "rosado": "rosé", "rosato": "rosé"}

# A bottle size at the end of a wine name: "750 mL", "(1.5L)", "- 75cl".
_BOTTLE_SIZE = re.compile(
    r"\s*[-(]?\s*\d+(?:[.,]\d+)?\s*(?:ml|cl|l)\s*\)?\s*$", re.IGNORECASE
)

# Grapes whose own name has a hyphen; any other hyphen joins a blend
# ("Grenache-Syrah-Mourvèdre").
_HYPHENATED_GRAPES = {
    "cabernet-sauvignon", "cabernet-franc", "pinot-noir", "pinot-meunier",
    "chenin-blanc", "sauvignon-blanc", "gros-manseng", "petit-manseng",
    "petit-verdot", "savagnin-rose", "carignan-noir", "touriga-nacional",
    "tinta-roriz", "nero-d'avola", "ugni-blanc", "folle-blanche",
}
# A grape named for its color ("Pinot-Gris", "Grenache-Blanc", "Muscat-Noir").
_GRAPE_COLORS = {"blanc", "blanche", "noir", "gris", "rose", "rosé", "bianco", "nero", "blanco", "tinto"}


def _is_hyphenated_grape(chunk: str) -> bool:
    """Whether a hyphen is part of one grape's name rather than joining a blend."""
    name = chunk.strip().lower()
    if name in _HYPHENATED_GRAPES:
        return True
    parts = [part.strip() for part in name.split("-")]
    return len(parts) == 2 and parts[1] in _GRAPE_COLORS


def _normalize_wine_type(val: Any) -> str:
    """Normalize wine type string."""
    t = _safe_str(val).strip().lower()
    t = _WINE_TYPE_ALIASES.get(t, t)
    return t if t in WINE_TYPES else "other"


def _normalize_label_suggestion(payload: dict[str, Any], image_path: str) -> dict[str, Any]:
    """Clean up and format the raw AI json payload for the wine database."""
    # An AI can get stuck repeating spaces or zeros, on which the patterns below
    # would take minutes, in the event loop.
    wine_name = " ".join(_safe_str(payload.get("wine_name")).split())[:200]

    # Drop a bottle size at the end of the name ("750 mL", "(1.5L)", "75cl").
    wine_name = _BOTTLE_SIZE.sub("", wine_name).strip()

    producer = _safe_str(payload.get("producer")).strip()
    region = _safe_str(payload.get("region")).strip()

    for suffix in ("docg", "doc", "aoc", "dop", "igp", "vdp"):
        if region.lower().endswith(f" {suffix}"):
            region = region[:-len(suffix)].strip()
        elif region.lower().endswith(f"({suffix})"):
            region = region[:-len(suffix)-2].strip()

    country = _safe_str(payload.get("country")).strip()
    raw_varietal = " ".join(_safe_str(payload.get("varietal")).split())[:500]

    # Split the blend on its separators first, so a hyphenated grape in a
    # list ("Cabernet-Sauvignon, Merlot") stays whole, and keep each grape's
    # own capitals ("Pinot Noir"): only the first letter is raised.
    grapes: list[str] = []
    for chunk in re.split(
        r"\s*(?:,|/|&|\band\b)\s*", re.sub(r"(?i)shiraz", "Syrah", raw_varietal)
    ):
        chunk = chunk.strip()
        if "-" in chunk and not _is_hyphenated_grape(chunk):
            grapes.extend(part.strip() for part in chunk.split("-") if part.strip())
        elif chunk:
            grapes.append(chunk)
    varietal = ", ".join(grape[:1].upper() + grape[1:] for grape in grapes)

    notes = _safe_str(payload.get("notes")).strip()

    raw_type = payload.get("wine_type")
    wine_type = _normalize_wine_type(raw_type) if raw_type else "unset"

    vintage = _safe_int(payload.get("vintage"))
    if vintage == 0:
        vintage = None

    price = _safe_float(payload.get("price"))
    if price == 0.0 or price == 0:
        price = None

    serving_temp = _safe_float(payload.get("serving_temp"))
    if serving_temp == 0:
        serving_temp = None

    alcohol_pct = _safe_float(payload.get("alcohol_pct"))
    if alcohol_pct is not None and not 0 < alcohol_pct < 100:
        alcohol_pct = None

    # Sécurité anti-zéro pour l'apogée : si l'IA renvoie 0, on traite comme "pas d'information" (None)
    aging_start_year = _safe_int(payload.get("aging_start_year"))
    if aging_start_year == 0:
        aging_start_year = None

    aging_end_year = _safe_int(payload.get("aging_end_year"))
    if aging_end_year == 0:
        aging_end_year = None

    # The best years only mean something inside the window.
    peak_start_year = _safe_int(payload.get("peak_start_year")) or None
    peak_end_year = _safe_int(payload.get("peak_end_year")) or None

    rating = _safe_int(payload.get("rating"))
    if rating is not None:
        rating = max(0, min(5, rating))

    if (
        aging_start_year is not None
        and aging_end_year is not None
        and aging_start_year > aging_end_year
    ):
        aging_start_year = None
        aging_end_year = None
    if (
        aging_start_year is None
        or aging_end_year is None
        or peak_start_year is None
        or peak_end_year is None
        or not aging_start_year <= peak_start_year <= peak_end_year <= aging_end_year
        # The whole window at its peak says nothing.
        or (peak_start_year, peak_end_year) == (aging_start_year, aging_end_year)
    ):
        peak_start_year = peak_end_year = None

    # URL SAQ optionnelle transmise par l'IA : seuls les liens http(s) sont retenus,
    # afin qu'un schéma « javascript: » ne puisse jamais atteindre la carte.
    saq_url = _safe_str(payload.get("saq_url")).strip()
    if saq_url and not saq_url.lower().startswith(("http://", "https://")):
        saq_url = ""

    return {
        "wine_name": wine_name,
        "producer": producer,
        "region": region,
        "country": country,
        "varietal": varietal,
        "vintage": vintage,
        "wine_type": wine_type,
        "price": price,
        "serving_temp": serving_temp,
        "alcohol_pct": alcohol_pct,
        "image_path": image_path,
        "saq_url": saq_url if saq_url else None,
        "aging_start_year": aging_start_year,
        "aging_end_year": aging_end_year,
        "peak_start_year": peak_start_year,
        "peak_end_year": peak_end_year,
        "rating": rating,
        "notes": notes,
    }


# The clockwise turn that brings each side of a photo to the top.
_TURN_TO_TOP = {"left": 90, "down": 180, "right": 270}


def _label_frame(payload: dict[str, Any]) -> dict[str, Any] | None:
    """How to turn and crop a label photo, from where the AI saw the label.

    rotate is in degrees clockwise. box holds the label's left, top, right and
    bottom edges as fractions of the photo before it is turned, or None when
    the AI gave none that makes sense: a wrong crop is worse than no crop.
    None altogether when there is nothing to do.
    """
    rotate = _TURN_TO_TOP.get(_safe_str(payload.get("letters_point")).strip().lower(), 0)
    # A missing edge is 0: an AI Task leaves out zeros, and a label can start
    # at the side of the photo.
    left, top, right, bottom = (
        _safe_float(payload.get(f"label_{edge}")) or 0
        for edge in ("left", "top", "right", "bottom")
    )
    box = None
    if (
        0 <= left < right <= 1000
        and 0 <= top < bottom <= 1000
        and min(right - left, bottom - top) >= 50
    ):
        box = [edge / 1000 for edge in (left, top, right, bottom)]
    return {"rotate": rotate, "box": box} if rotate or box else None


@callback
def async_register_websockets(hass: HomeAssistant) -> None:
    """Register websocket commands."""
    websocket_api.async_register_command(hass, ws_get_data)
    websocket_api.async_register_command(hass, ws_subscribe)
    websocket_api.async_register_command(hass, ws_save_cellar)
    websocket_api.async_register_command(hass, ws_reorder_cellars)
    websocket_api.async_register_command(hass, ws_delete_cellar)
    websocket_api.async_register_command(hass, ws_save_bottle)
    websocket_api.async_register_command(hass, ws_consume_bottle)
    websocket_api.async_register_command(hass, ws_restore_consumed_bottle)
    websocket_api.async_register_command(hass, ws_delete_bottle)
    websocket_api.async_register_command(hass, ws_move_bottle)
    websocket_api.async_register_command(hass, ws_swap_bottles)
    websocket_api.async_register_command(hass, ws_upload_label_image)
    websocket_api.async_register_command(hass, ws_unified_analyze)
    websocket_api.async_register_command(hass, ws_replace_label_images)
    websocket_api.async_register_command(hass, ws_find_label_pictures)
    websocket_api.async_register_command(hass, ws_consume_bottles)
    websocket_api.async_register_command(hass, ws_update_bottles)
    websocket_api.async_register_command(hass, ws_move_bottles)
    websocket_api.async_register_command(hass, ws_delete_bottles)
    websocket_api.async_register_command(hass, ws_update_consumed)
    websocket_api.async_register_command(hass, ws_save_wish)
    websocket_api.async_register_command(hass, ws_delete_wish)
    websocket_api.async_register_command(hass, ws_save_taste)
    websocket_api.async_register_command(hass, ws_recommend)
    websocket_api.async_register_command(hass, ws_import)


@websocket_api.websocket_command({vol.Required("type"): WS_TYPE_GET_DATA})
@websocket_api.async_response
async def ws_get_data(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Send the cellars, bottles and consumption history.

    The card works out its statistics from these itself.
    """
    if (store := _get_store(hass, connection, msg)) is None:
        return

    entry_data = _loaded_entry_data(hass) or {}
    entry = entry_data.get("entry")
    options = entry.options if entry else {}
    ai_configured = bool(
        options.get(OPTION_AI_TASK_ENTITY) or options.get(OPTION_GEMINI_API_KEY)
    )
    revision = store.revision
    data = await store.async_export_cached()
    connection.send_result(
        msg["id"],
        {
            "cellars": data["cellars"],
            "bottles": data["bottles"],
            "loose_bottles": data["loose_bottles"],
            "consumed_bottles": data["consumed_bottles"],
            "wishlist": data["wishlist"],
            "taste": data["taste"],
            # The subscription below sends this when it changes.
            "revision": revision,
            # The card offers label reading only when it can work, and
            # hides what a read-only user cannot do.
            "ai_configured": ai_configured,
            "picture_search": ai_configured and bool(options.get(OPTION_PICTURE_SEARCH)),
            "can_write": _can_write(connection),
        },
    )


def _current_revision(hass: HomeAssistant) -> str | None:
    """The loaded entry's data revision, or None when nothing is loaded."""
    if entry_data := _loaded_entry_data(hass):
        return entry_data["store"].revision
    return None


@websocket_api.websocket_command({vol.Required("type"): WS_TYPE_SUBSCRIBE})
@callback
def ws_subscribe(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Tell the card when the data changes, so every open dashboard stays current.

    Each event carries the data's revision: right away (a client that was
    disconnected learns whether it missed a change), after every save, and
    when the entry is set up again. Read-only users may subscribe; Home
    Assistant only lets admins subscribe to custom bus events.
    """

    @callback
    def _forward(_payload: Any = None) -> None:
        connection.send_message(
            websocket_api.event_message(msg["id"], {"revision": _current_revision(hass)})
        )

    connection.subscriptions[msg["id"]] = async_dispatcher_connect(
        hass, SIGNAL_DATA_CHANGED, _forward
    )
    connection.send_result(msg["id"])
    _forward()


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_SAVE_CELLAR,
    vol.Optional("cellar_id"): str,
    vol.Required("name"): str,
    vol.Required("shelves"): list,
    vol.Optional("display_order", default=0): int,
    vol.Optional("bg_color", default=""): str,
    vol.Optional("expected_updated_at"): str,
    # Its sensors, and the limits set for them in °C and %.
    vol.Optional("climate"): {
        vol.Optional("temperature_entity", default=""): str,
        vol.Optional("humidity_entity", default=""): str,
        vol.Optional("temperature_min"): _NUMBER,
        vol.Optional("temperature_max"): _NUMBER,
        vol.Optional("humidity_min"): _NUMBER,
        vol.Optional("humidity_max"): _NUMBER,
    },
})
@websocket_api.async_response
async def ws_save_cellar(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Handle save cellar command."""
    if (store := _get_store(hass, connection, msg)) is None:
        return

    try:
        await store.async_save_cellar(
            cellar_id=msg.get("cellar_id"),
            name=msg["name"],
            shelves=msg["shelves"],
            display_order=msg.get("display_order", 0),
            bg_color=msg.get("bg_color", ""),
            expected_updated_at=msg.get("expected_updated_at"),
            climate=msg.get("climate"),
        )
        connection.send_result(msg["id"], {"status": "success"})
    except Exception as err:
        _send_failure(connection, msg, "save_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_REORDER_CELLARS,
    # Cellar id -> its new display_order.
    vol.Required("display_orders"): {str: int},
})
@websocket_api.async_response
async def ws_reorder_cellars(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Change the order of several cellars at once, touching nothing else."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        await store.async_reorder_cellars(msg["display_orders"])
        connection.send_result(msg["id"], {"status": "success"})
    except Exception as err:
        _send_failure(connection, msg, "save_failed", err)


@websocket_api.websocket_command({vol.Required("type"): WS_TYPE_DELETE_CELLAR, vol.Required("cellar_id"): str})
@websocket_api.async_response
async def ws_delete_cellar(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Handle delete cellar command."""
    if (store := _get_store(hass, connection, msg)) is None:
        return

    target_cellar_id = str(msg["cellar_id"])

    try:
        await store.async_delete_cellar(target_cellar_id)
        connection.send_result(msg["id"], {"status": "success"})
    except Exception as err:
        _send_failure(connection, msg, "delete_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_SAVE_BOTTLE,
    vol.Optional("bottle_id"): str,
    # Without a cellar, a bottle without a slot: see "place" below.
    vol.Optional("cellar_id", default=""): str,
    vol.Optional("shelf_id", default=""): str,
    vol.Optional("lane", default="front"): str,
    vol.Optional("position", default=1): int,
    vol.Required("wine_name"): str,
    vol.Optional("producer", default=""): str,
    vol.Optional("region", default=""): str,
    vol.Optional("country", default=""): str,
    vol.Optional("varietal", default=""): str,
    vol.Optional("vintage"): vol.Any(int, None),
    vol.Optional("wine_type", default="other"): str,
    vol.Optional("price"): vol.Any(float, int, None),
    vol.Optional("serving_temp"): vol.Any(float, int, None),
    vol.Optional("alcohol_pct"): vol.Any(float, int, None),
    vol.Optional("image_path", default=""): _PHOTO,
    vol.Optional("barcode", default=""): str,
    vol.Optional("saq_url"): vol.Any(str, None),
    vol.Optional("aging_start_year"): vol.Any(int, None),
    vol.Optional("aging_end_year"): vol.Any(int, None),
    vol.Optional("peak_start_year"): vol.Any(int, None),
    vol.Optional("peak_end_year"): vol.Any(int, None),
    vol.Optional("size_ml"): vol.Any(int, None),
    vol.Optional("purchased_at"): str,
    vol.Optional("shop"): str,
    vol.Optional("place", default=""): vol.In(("", *PLACES)),
    vol.Optional("place_note", default=""): str,
    vol.Optional("expected_at", default=""): str,
    # How many to add, for new bottles without a slot.
    vol.Optional("quantity", default=1): int,
    vol.Optional("rating"): _NUMBER,
    vol.Optional("notes", default=""): str,
    # The bottle's updated_at as the client loaded it (edits only).
    vol.Optional("expected_updated_at"): str,
    # About the label photo; see WineCellarStore.
    vol.Optional("label_checked"): bool,
    vol.Optional("same_photo", default=False): bool,
    # Other bottles of this wine, and which details to give them: those they
    # are missing (fill), and those to copy whatever they have (replace).
    vol.Optional("same_wine"): {
        vol.Required("bottle_ids"): [str],
        vol.Optional("fill", default=list): [vol.In(SHARED_DETAILS)],
        vol.Optional("replace", default=list): [vol.In(set(SHARED_DETAILS) - {"image_path"})],
    },
})
@websocket_api.async_response
async def ws_save_bottle(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Handle save bottle command securely by unpacking arguments."""
    if (store := _get_store(hass, connection, msg)) is None:
        return

    bottle_id = msg.get("bottle_id")

    try:
        saved_id = await store.async_save_bottle(
            bottle_id=bottle_id,
            cellar_id=msg["cellar_id"],
            shelf_id=msg["shelf_id"],
            lane=msg["lane"],
            position=int(msg["position"]),
            wine_name=msg["wine_name"],
            producer=msg.get("producer", ""),
            vintage=msg.get("vintage"),
            region=msg.get("region", ""),
            country=msg.get("country", ""),
            varietal=msg.get("varietal", ""),
            wine_type=msg.get("wine_type", "other"),
            price=msg.get("price"),
            serving_temp=msg.get("serving_temp"),
            alcohol_pct=msg.get("alcohol_pct"),
            image_path=msg.get("image_path", ""),
            barcode=msg.get("barcode", ""),
            saq_url=msg.get("saq_url"),
            aging_start_year=msg.get("aging_start_year"),
            aging_end_year=msg.get("aging_end_year"),
            peak_start_year=msg.get("peak_start_year"),
            peak_end_year=msg.get("peak_end_year"),
            size_ml=msg.get("size_ml"),
            purchased_at=msg.get("purchased_at", ""),
            shop=msg.get("shop", ""),
            # A dashboard left open since version 2.5 does not know these.
            keep=NEWER_DETAILS - msg.keys(),
            place=msg["place"],
            place_note=msg["place_note"],
            expected_at=msg["expected_at"],
            quantity=msg["quantity"],
            rating=msg.get("rating"),
            notes=msg.get("notes", ""),
            expected_updated_at=msg.get("expected_updated_at"),
            label_checked=msg.get("label_checked"),
            same_photo=msg["same_photo"],
            same_wine=msg.get("same_wine"),
        )
        connection.send_result(msg["id"], {"status": "success", "bottle_id": saved_id})
    except Exception as err:
        _send_failure(connection, msg, "save_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_CONSUME_BOTTLE,
    vol.Required("bottle_id"): str,
    **_JOURNAL_SCHEMA,
})
@websocket_api.async_response
async def ws_consume_bottle(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Handle consume bottle command."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        consumed_id = await store.async_consume_bottle(msg["bottle_id"], **_journal(msg))
        # The history record's id lets the card undo this (restore_consumed_bottle).
        connection.send_result(msg["id"], {"status": "success", "consumed_id": consumed_id})
    except Exception as err:
        _send_failure(connection, msg, "consume_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_RESTORE_BOTTLE,
    vol.Required("consumed_id"): str,
    # Its slot is taken or gone: put it with the bottles outside a cellar.
    vol.Optional("without_slot", default=False): bool,
})
@websocket_api.async_response
async def ws_restore_consumed_bottle(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Handle the undo of a consume: put the bottle back in its slot."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        bottle_id = await store.async_restore_consumed_bottle(
            msg["consumed_id"], msg["without_slot"]
        )
        connection.send_result(msg["id"], {"status": "success", "bottle_id": bottle_id})
    except Exception as err:
        _send_failure(connection, msg, "restore_failed", err)


@websocket_api.websocket_command({vol.Required("type"): WS_TYPE_DELETE_BOTTLE, vol.Required("bottle_id"): str})
@websocket_api.async_response
async def ws_delete_bottle(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Handle delete bottle command."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        await store.async_delete_bottle(msg["bottle_id"])
        connection.send_result(msg["id"], {"status": "success"})
    except Exception as err:
        _send_failure(connection, msg, "delete_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_MOVE_BOTTLE,
    vol.Required("bottle_id"): str,
    vol.Required("cellar_id"): str,
    vol.Required("shelf_id"): str,
    vol.Required("lane"): str,
    vol.Required("position"): int
})
@websocket_api.async_response
async def ws_move_bottle(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Handle move bottle command securely with keyword arguments."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        await store.async_move_bottle(
            bottle_id=str(msg["bottle_id"]),
            cellar_id=str(msg["cellar_id"]),
            shelf_id=str(msg["shelf_id"]),
            lane=str(msg["lane"]),
            position=int(msg["position"])
        )
        connection.send_result(msg["id"], {"status": "success"})
    except Exception as err:
        _send_failure(connection, msg, "move_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_SWAP_BOTTLES,
    vol.Required("source_id"): str,
    vol.Required("dest_id"): str,
})
@websocket_api.async_response
async def ws_swap_bottles(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Handle atomic swap bottles command securely."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        await store.async_swap_bottles(
            source_id=str(msg["source_id"]),
            dest_id=str(msg["dest_id"])
        )
        connection.send_result(msg["id"], {"status": "success"})
    except Exception as err:
        _send_failure(connection, msg, "swap_failed", err)


@websocket_api.websocket_command({vol.Required("type"): WS_TYPE_UPLOAD_LABEL_IMAGE, vol.Required("filename"): str, vol.Required("data_base64"): str})
@websocket_api.async_response
async def ws_upload_label_image(hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]) -> None:
    """Handle image upload command."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        path = await store.async_upload_label_image(msg["filename"], msg["data_base64"])
        connection.send_result(msg["id"], {"image_path": path})
    except Exception as err:
        _send_failure(connection, msg, "upload_failed", err)


# What a bottle's sheet knows about the wine.
_WINE_SCHEMA = {
    vol.Required("wine_name"): str,
    vol.Optional("producer"): str,
    vol.Optional("vintage"): vol.Any(int, None),
    vol.Optional("wine_type"): str,
    vol.Optional("varietal"): str,
    vol.Optional("region"): str,
    vol.Optional("country"): str,
}


async def _async_vision(hass: HomeAssistant) -> ModuleType:
    """The AI the owner chose in Home Assistant, else their own Gemini key.

    Both modules answer the same way. Imported on first use, in the executor:
    importing pydantic would block the event loop.
    """
    entry_data = _loaded_entry_data(hass)
    use_ai_task = entry_data and entry_data["entry"].options.get(OPTION_AI_TASK_ENTITY)
    return await async_import_module(
        hass, f"{__package__}.{'ai_task_vision' if use_ai_task else 'gemini_vision'}"
    )


def _send_ai_failure(
    connection: websocket_api.ActiveConnection, msg: dict[str, Any], err: Exception
) -> None:
    if isinstance(err, ValueError):
        # The AI's errors may quote JSON; keep its punctuation out of the card.
        err = ValueError(str(err).replace("{", "[").replace("}", "]").replace('"', "'"))
    _send_failure(connection, msg, "analyze_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_REPLACE_LABEL_IMAGES,
    # The address of a photo in use, and of the one to use instead ("" to only
    # note that it was checked).
    vol.Required("photos"): {_PHOTO: _PHOTO},
})
@websocket_api.async_response
async def ws_replace_label_images(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Replace label photos with turned and cropped versions of them."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        count = await store.async_replace_label_images(msg["photos"])
        connection.send_result(msg["id"], {"replaced": count})
    except Exception as err:
        _send_failure(connection, msg, "save_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_FIND_LABEL_PICTURES,
    vol.Required("wine"): _WINE_SCHEMA,
})
@websocket_api.async_response
async def ws_find_label_pictures(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Look for pictures of a wine on the web, for the user to pick one."""
    if _get_store(hass, connection, msg) is None:
        return
    wine = msg["wine"]
    if not wine["wine_name"].strip():
        connection.send_error(msg["id"], "missing_data", "Wine name is required.")
        return
    if not _loaded_entry_data(hass)["entry"].options.get(OPTION_PICTURE_SEARCH):
        connection.send_error(
            msg["id"], "not_enabled", "Picture search is turned off in the integration options."
        )
        return
    try:
        vision = await _async_vision(hass)
        pages = await vision.async_find_picture_pages(hass, wine)
        pictures = await async_find_pictures(hass, pages, wine)
        connection.send_result(msg["id"], {"pictures": pictures})
    except Exception as err:
        _send_ai_failure(connection, msg, err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_UNIFIED_ANALYZE,
    vol.Optional("barcode", default=""): str,
    vol.Optional("image_path", default=""): _PHOTO,
    # Only say how to turn and crop the photo, without reading the label.
    vol.Optional("frame_only", default=False): bool,
    # A bottle typed in by hand, to look up what is missing.
    vol.Optional("wine"): _WINE_SCHEMA,
    # The card's language, for the details an AI writes.
    vol.Optional("language", default=""): str,
})
@websocket_api.async_response
async def ws_unified_analyze(
    hass: HomeAssistant,
    connection: websocket_api.ActiveConnection,
    msg: dict[str, Any],
) -> None:
    """Unified analyze flow: a typed-in wine, a barcode, or else a label image."""
    # It spends the owner's AI quota and deletes the scanned photo.
    if not _can_write(connection):
        connection.send_error(
            msg["id"], "unauthorized", "Read-only users cannot analyze labels."
        )
        return

    barcode = "".join(ch for ch in _safe_str(msg.get("barcode", "")) if ch.isdigit())
    image_path = _safe_str(msg.get("image_path", "")).strip()

    wine = msg.get("wine")
    if wine and not wine["wine_name"].strip():
        connection.send_error(msg["id"], "missing_data", "Wine name is required.")
        return

    if not wine and not barcode and not image_path:
        connection.send_error(
            msg["id"],
            "missing_data",
            "Please provide a barcode or upload a label photo.",
        )
        return

    # A barcode photo the card uploaded only for this scan, deleted however
    # the scan ends. Judged by the file's own name, never through "..", so
    # no label a bottle uses can be passed off as one.
    scan = PurePosixPath(image_path)
    is_scan = (
        bool(image_path)
        and scan.name.startswith("temp_barcode_")
        and ".." not in scan.parts
    )

    try:
        vision = await _async_vision(hass)

        if wine:
            details = await vision.async_complete_wine(hass, wine, msg["language"])
            connection.send_result(msg["id"], details)
            return

        if msg["frame_only"] and image_path:
            frame = await vision.async_frame_label(hass, image_path)
            connection.send_result(msg["id"], {"label_frame": frame})
            return

        if is_scan and not barcode:
            barcode_result = await vision.async_extract_barcode_from_image(hass, image_path)
            extracted = barcode_result.get("barcode", "")

            if not extracted:
                connection.send_result(
                    msg["id"],
                    {"message": "No reliable barcode detected.", "suggestion": None},
                )
                return

            connection.send_result(
                msg["id"],
                {
                    "message": "Barcode detected.",
                    "suggestion": {"barcode": extracted},
                    "official_image_url": None,
                },
            )
            return

        result = await vision.async_analyze_wine(
            hass,
            barcode=barcode or None,
            image_path=image_path or None,
            language=msg["language"],
        )

        result["official_image_path"] = None
        connection.send_result(msg["id"], result)

    except Exception as err:
        _send_ai_failure(connection, msg, err)

    finally:
        if is_scan and (entry_data := _loaded_entry_data(hass)):
            await entry_data["store"].async_delete_image(image_path)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_CONSUME_BOTTLES,
    vol.Required("bottle_ids"): [str],
    **_JOURNAL_SCHEMA,
})
@websocket_api.async_response
async def ws_consume_bottles(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Move several bottles to the journal."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        ids = await store.async_consume_bottles(msg["bottle_ids"], **_journal(msg))
        connection.send_result(msg["id"], {"consumed_ids": ids})
    except Exception as err:
        _send_failure(connection, msg, "consume_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_UPDATE_BOTTLES,
    vol.Required("bottle_ids"): [str],
    vol.Required("changes"): {str: vol.Any(str, float, int, None)},
})
@websocket_api.async_response
async def ws_update_bottles(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Give several bottles the same details."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        count = await store.async_update_bottles(msg["bottle_ids"], msg["changes"])
        connection.send_result(msg["id"], {"changed": count})
    except Exception as err:
        _send_failure(connection, msg, "save_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_MOVE_BOTTLES,
    vol.Required("bottle_ids"): [str],
    # Without a cellar: to the bottles outside one.
    vol.Optional("cellar_id", default=""): str,
    vol.Optional("shelf_id", default=""): str,
    vol.Optional("place", default=""): vol.In(("", *PLACES)),
    vol.Optional("place_note"): str,
    vol.Optional("expected_at"): str,
})
@websocket_api.async_response
async def ws_move_bottles(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Move bottles to the next free slots of a cellar, or out of the cellars."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        count = await store.async_move_bottles(
            msg["bottle_ids"],
            msg["cellar_id"],
            shelf_id=msg["shelf_id"],
            place=msg["place"],
            place_note=msg.get("place_note"),
            expected_at=msg.get("expected_at"),
        )
        connection.send_result(msg["id"], {"moved": count})
    except Exception as err:
        _send_failure(connection, msg, "move_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_DELETE_BOTTLES,
    vol.Required("bottle_ids"): [str],
})
@websocket_api.async_response
async def ws_delete_bottles(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Delete several bottles for good."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        count = await store.async_delete_bottles(msg["bottle_ids"])
        connection.send_result(msg["id"], {"deleted": count})
    except Exception as err:
        _send_failure(connection, msg, "delete_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_UPDATE_CONSUMED,
    vol.Required("consumed_id"): str,
    vol.Optional("consumed_reason"): vol.In(CONSUME_REASONS),
    vol.Optional("consumed_at"): str,
    vol.Optional("rating"): _NUMBER,
    vol.Optional("tasting_note"): str,
    vol.Optional("occasion"): str,
})
@websocket_api.async_response
async def ws_update_consumed(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Change what the journal says about a bottle."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    changes = {key: value for key, value in msg.items() if key not in ("id", "type", "consumed_id")}
    try:
        await store.async_update_consumed(msg["consumed_id"], changes)
        connection.send_result(msg["id"], {"status": "success"})
    except Exception as err:
        _send_failure(connection, msg, "save_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_SAVE_WISH,
    vol.Optional("wish_id"): str,
    vol.Optional("wine_name"): str,
    vol.Optional("producer"): str,
    vol.Optional("vintage"): vol.Any(int, None),
    vol.Optional("wine_type"): vol.In(WINE_TYPES),
    vol.Optional("varietal"): str,
    vol.Optional("region"): str,
    vol.Optional("country"): str,
    vol.Optional("size_ml"): vol.Any(int, None),
    vol.Optional("price"): _NUMBER,
    vol.Optional("image_path"): _PHOTO,
    vol.Optional("barcode"): str,
    vol.Optional("saq_url"): vol.Any(str, None),
    vol.Optional("notes"): str,
    vol.Optional("quantity"): int,
    vol.Optional("done"): bool,
})
@websocket_api.async_response
async def ws_save_wish(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Add a wine to the wish list, or change one there."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    changes = {key: value for key, value in msg.items() if key not in ("id", "type", "wish_id")}
    try:
        wish_id = await store.async_save_wish(msg.get("wish_id"), changes)
        connection.send_result(msg["id"], {"wish_id": wish_id})
    except Exception as err:
        _send_failure(connection, msg, "save_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_DELETE_WISH,
    vol.Required("wish_ids"): [str],
})
@websocket_api.async_response
async def ws_delete_wish(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Take wines off the wish list."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        await store.async_delete_wishes(msg["wish_ids"])
        connection.send_result(msg["id"], {"status": "success"})
    except Exception as err:
        _send_failure(connection, msg, "delete_failed", err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_SAVE_TASTE,
    vol.Required("taste"): str,
})
@websocket_api.async_response
async def ws_save_taste(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Remember what the owner likes, for recommendations."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        await store.async_save_taste(msg["taste"])
        connection.send_result(msg["id"], {"status": "success"})
    except Exception as err:
        _send_failure(connection, msg, "save_failed", err)


async def async_recommending_ai(hass: HomeAssistant) -> ModuleType | None:
    """The AI that recommends wines, or None when none is set up."""
    entry_data = _loaded_entry_data(hass)
    options = entry_data["entry"].options if entry_data else {}
    if options.get(OPTION_AI_TASK_ENTITY) or options.get(OPTION_GEMINI_API_KEY):
        return await _async_vision(hass)
    return None


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_RECOMMEND,
    vol.Optional("criteria", default=""): str,
    vol.Optional("meal", default=""): vol.In(("", *MEALS)),
    vol.Optional("wine_type", default=""): vol.In(("", *WINE_TYPES)),
    vol.Optional("max_price"): _NUMBER,
    vol.Optional("cellar_id", default=""): str,
    vol.Optional("language", default=""): str,
})
@websocket_api.async_response
async def ws_recommend(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Recommend what to open. The AI is the owner's: read-only users get the rules."""
    if (entry_data := _loaded_entry_data(hass)) is None:
        connection.send_error(msg["id"], "no_entry", "Wine Cellar Manager is not loaded.")
        return
    try:
        vision = await async_recommending_ai(hass) if _can_write(connection) else None
        result = await async_recommend(
            hass,
            await entry_data["store"].async_get_cached(),
            vision,
            criteria=msg["criteria"],
            meal=msg["meal"],
            wine_type=msg["wine_type"],
            max_price=msg.get("max_price"),
            cellar_id=msg["cellar_id"],
            language=msg["language"][:20],
        )
        connection.send_result(msg["id"], result)
    except Exception as err:
        _send_ai_failure(connection, msg, err)


@websocket_api.websocket_command({
    vol.Required("type"): WS_TYPE_IMPORT,
    vol.Required("text"): str,
    # Only say what the file holds, without adding anything.
    vol.Optional("preview", default=False): bool,
    # What the rows are, when not what the file itself says.
    vol.Optional("target", default=""): vol.In(("", "bottles", "consumed_bottles", "wishlist")),
    # The cellar whose free slots they go to; "" to place them later.
    vol.Optional("cellar_id", default=""): str,
})
@websocket_api.async_response
async def ws_import(
    hass: HomeAssistant, connection: websocket_api.ActiveConnection, msg: dict[str, Any]
) -> None:
    """Read a wine list from a CSV file, and add it unless it is only a preview."""
    if (store := _get_store(hass, connection, msg)) is None:
        return
    try:
        found = await hass.async_add_executor_job(
            transfer.read_wines, msg["text"], dt_util.now().date(), hass.config.country == "US"
        )
        data = await store.async_get_cached()
        # A row of this cellar's own export is still here: adding it again
        # would only double it.
        here = {
            item["id"]
            for name in ("bottles", "loose_bottles", "consumed_bottles", "wishlist")
            for item in data[name]
        } | {item["original_bottle_id"] for item in data["consumed_bottles"]}
        wines = [wine for wine in found.wines if wine.get("id") not in here]
        if msg["target"]:
            wines = transfer.as_list(wines, msg["target"])
        if not msg["preview"]:
            added = await store.async_add_bottles(wines, msg["cellar_id"])
            added.pop("ids")
            connection.send_result(msg["id"], added)
            return
        counts = dict.fromkeys(("bottles", "loose_bottles", "consumed_bottles", "wishlist"), 0)
        for wine in wines:
            counts[wine["list"]] += 1
        titles = {transfer.wine_title(b).lower() for b in (*data["bottles"], *data["loose_bottles"])}
        connection.send_result(msg["id"], {
            "format": found.format,
            "counts": counts,
            "examples": transfer.preview(wines),
            "already_here": len(found.wines) - len(wines),
            # Wines you have bottles of: perhaps the same ones.
            "similar": len({
                title for wine in wines
                if wine["list"] in ("bottles", "loose_bottles")
                and (title := transfer.wine_title(wine).lower()) in titles
            }),
            "skipped": found.skipped[:20],
            "skipped_count": len(found.skipped),
            "unused_columns": found.unused_columns[:30],
            "currency": found.currency,
        })
    except Exception as err:
        _send_failure(connection, msg, "import_failed", err)
