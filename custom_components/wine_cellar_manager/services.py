"""The actions, for automations and scripts."""
from __future__ import annotations

import logging
from typing import Any

import voluptuous as vol
from homeassistant.auth.permissions.const import POLICY_CONTROL
from homeassistant.core import (
    HomeAssistant,
    ServiceCall,
    ServiceResponse,
    SupportsResponse,
)
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import config_validation as cv
from homeassistant.util import dt as dt_util

from .const import (
    CONSUME_REASONS,
    DOMAIN,
    SERVICE_ADD_BOTTLE,
    SERVICE_CONSUME_BOTTLE,
    SERVICE_GET_BOTTLES,
    SERVICE_MOVE_BOTTLE,
    SERVICE_REBUILD_READY,
    SERVICE_RECOMMEND,
    WINE_TYPES,
)
from .drinking import STAGES, drink_stage, wine_title
from .recommend import MAX_PICKS, MEALS, async_recommend, fold
from .sensor import where_text
from .storage import MAX_QUANTITY, WineCellarStore
from .websocket_api import _loaded_entry_data, async_recommending_ai

_LOGGER = logging.getLogger(__name__)

_YEAR = vol.All(vol.Coerce(int), vol.Range(min=1800, max=2200))
_STARS = vol.All(vol.Coerce(float), vol.Range(min=0, max=5))
_AMOUNT = vol.All(vol.Coerce(float), vol.Range(min=0))
_DAY = vol.All(cv.date, lambda day: day.isoformat())
# The picker offers "rose": Home Assistant allows no accents in the key of a text.
_WINE_TYPE = vol.All(lambda value: "rosé" if value == "rose" else value, vol.In(WINE_TYPES))

ADD_SCHEMA = vol.Schema({
    vol.Required("wine_name"): cv.string,
    vol.Optional("producer"): cv.string,
    vol.Optional("vintage"): _YEAR,
    vol.Optional("wine_type"): _WINE_TYPE,
    vol.Optional("varietal"): cv.string,
    vol.Optional("region"): cv.string,
    vol.Optional("country"): cv.string,
    vol.Optional("size_ml"): vol.All(vol.Coerce(int), vol.Range(min=20, max=30000)),
    vol.Optional("price"): _AMOUNT,
    vol.Optional("purchased_at"): _DAY,
    vol.Optional("shop"): cv.string,
    vol.Optional("aging_start_year"): _YEAR,
    vol.Optional("aging_end_year"): _YEAR,
    vol.Optional("rating"): _STARS,
    vol.Optional("notes"): cv.string,
    vol.Optional("quantity", default=1): vol.All(
        vol.Coerce(int), vol.Range(min=1, max=MAX_QUANTITY)
    ),
    vol.Optional("cellar"): cv.string,
    vol.Optional("place_note"): cv.string,
})
CONSUME_SCHEMA = vol.Schema({
    vol.Required("bottle_id"): cv.string,
    vol.Optional("reason", default="drank"): vol.In(CONSUME_REASONS),
    vol.Optional("rating"): _STARS,
    vol.Optional("tasting_note", default=""): cv.string,
    vol.Optional("occasion", default=""): cv.string,
    vol.Optional("consumed_at", default=""): vol.Any("", _DAY),
})
MOVE_SCHEMA = vol.Schema({
    vol.Required("bottle_id"): vol.All(cv.ensure_list, [cv.string]),
    vol.Optional("cellar"): cv.string,
    vol.Optional("place_note"): cv.string,
})
GET_SCHEMA = vol.Schema({
    vol.Optional("text", default=""): cv.string,
    vol.Optional("wine_type"): _WINE_TYPE,
    vol.Optional("stage"): vol.All(cv.ensure_list, [vol.In(STAGES)]),
    vol.Optional("cellar"): cv.string,
})
RECOMMEND_SCHEMA = vol.Schema({
    vol.Optional("criteria", default=""): cv.string,
    vol.Optional("meal"): vol.In(MEALS),
    vol.Optional("wine_type"): _WINE_TYPE,
    vol.Optional("max_price"): _AMOUNT,
    vol.Optional("cellar"): cv.string,
    vol.Optional("count", default=MAX_PICKS): vol.All(
        vol.Coerce(int), vol.Range(min=1, max=MAX_PICKS)
    ),
})

# What get_bottles tells about a bottle.
_FIELDS = (
    "id", "wine_name", "producer", "vintage", "wine_type", "varietal", "region", "country",
    "size_ml", "price", "purchased_at", "shop", "aging_start_year", "peak_start_year",
    "peak_end_year", "aging_end_year", "rating", "notes",
)


# The store's errors that an action can cause, and their translations.
_ERRORS = {
    "Bottle not found": "no_such_bottle",
    "Not enough free slots": "not_enough_slots",
    "The drinking window's years are not in order": "years_order",
    "This wine is no longer on the wish list": "no_such_wish",
    "Wine name is required": "no_wine_name",
}


def action_error(err: ValueError) -> ServiceValidationError:
    """An error of the store as an action reports it."""
    if key := _ERRORS.get(str(err)):
        return ServiceValidationError(translation_domain=DOMAIN, translation_key=key)
    return ServiceValidationError(str(err))


def _store(hass: HomeAssistant) -> WineCellarStore:
    if (entry_data := _loaded_entry_data(hass)) is None:
        # The caller (an automation, the developer tools) sees why.
        raise ServiceValidationError(translation_domain=DOMAIN, translation_key="not_loaded")
    return entry_data["store"]


async def _async_may_change(hass: HomeAssistant, call: ServiceCall) -> bool:
    """Whether whoever calls may change the cellar (not a read-only user).

    Home Assistant lets every user call an action of an integration, so it is
    up to the action. An automation calls without a user.
    """
    if call.context.user_id is None:
        return True
    user = await hass.auth.async_get_user(call.context.user_id)
    return user is not None and user.permissions.access_all_entities(POLICY_CONTROL)


async def _async_store_to_change(hass: HomeAssistant, call: ServiceCall) -> WineCellarStore:
    if not await _async_may_change(hass, call):
        raise Unauthorized(context=call.context)
    return _store(hass)


def _cellar_id(data: dict[str, Any], name: str | None) -> str:
    """The cellar with this name or id; "" when none is given."""
    if not (wanted := (name or "").strip()):
        return ""
    for cellar in data["cellars"]:
        if cellar["id"] == wanted or cellar["name"].strip().lower() == wanted.lower():
            return cellar["id"]
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="no_such_cellar",
        translation_placeholders={"cellar": wanted},
    )


def describe(data: dict[str, Any], bottle: dict[str, Any]) -> dict[str, Any]:
    """A bottle, as an action answers with it."""
    return {
        **{key: bottle[key] for key in _FIELDS},
        "title": wine_title(bottle),
        "stage": drink_stage(bottle, dt_util.now().year),
        "where": where_text(data, bottle),
    }


async def async_register_services(hass: HomeAssistant) -> None:
    """Register the actions of Wine Cellar Manager."""

    async def handle_rebuild_ready(call: ServiceCall) -> None:
        store = _store(hass)
        _LOGGER.debug("Wine Cellar Manager: drinking-window data rebuild started.")
        # "ready_to_drink" and "past_peak" are worked out for today's date each
        # time the card reads the data. Saving it unchanged sends the change
        # notifications (the sensors, open cards and the
        # wine_cellar_manager_data_changed event), so whatever listens
        # refreshes. Under the store lock, like every other save.
        await store.async_resave()

    async def handle_add(call: ServiceCall) -> ServiceResponse:
        store = await _async_store_to_change(hass, call)
        wine = dict(call.data)
        cellar_id = _cellar_id(await store.async_get_cached(), wine.pop("cellar", None))
        quantity = wine.pop("quantity")
        try:
            added = await store.async_add_bottles([wine] * quantity, cellar_id, strict=True)
        except ValueError as err:
            raise action_error(err) from err
        return {"bottle_ids": added["ids"]}

    async def handle_consume(call: ServiceCall) -> None:
        store = await _async_store_to_change(hass, call)
        journal = dict(call.data)
        try:
            await store.async_consume_bottle(journal.pop("bottle_id"), **journal)
        except ValueError as err:
            raise action_error(err) from err

    async def handle_move(call: ServiceCall) -> None:
        store = await _async_store_to_change(hass, call)
        cellar_id = _cellar_id(await store.async_get_cached(), call.data.get("cellar"))
        try:
            await store.async_move_bottles(
                call.data["bottle_id"],
                cellar_id,
                place="" if cellar_id else "storage",
                place_note=call.data.get("place_note"),
            )
        except ValueError as err:
            raise action_error(err) from err

    async def handle_get(call: ServiceCall) -> ServiceResponse:
        data = await _store(hass).async_get_cached()
        cellar_id = _cellar_id(data, call.data.get("cellar"))
        words = fold(call.data["text"]).split()
        found = []
        for bottle in (*data["bottles"], *data["loose_bottles"]):
            if cellar_id and bottle["cellar_id"] != cellar_id:
                continue
            if (wanted := call.data.get("wine_type")) and bottle["wine_type"] != wanted:
                continue
            answer = describe(data, bottle)
            if (stages := call.data.get("stage")) and answer["stage"] not in stages:
                continue
            known = fold(" ".join(str(value) for value in answer.values() if value))
            if all(word in known for word in words):
                found.append(answer)
        found.sort(key=lambda answer: (answer["aging_end_year"] or 9999, answer["title"]))
        return {"bottles": found, "count": len(found)}

    async def handle_recommend(call: ServiceCall) -> ServiceResponse:
        data = await _store(hass).async_get_cached()
        result = await async_recommend(
            hass,
            data,
            # The AI is the owner's: read-only users get the rules.
            await async_recommending_ai(hass) if await _async_may_change(hass, call) else None,
            criteria=call.data["criteria"],
            meal=call.data.get("meal", ""),
            wine_type=call.data.get("wine_type", ""),
            max_price=call.data.get("max_price"),
            cellar_id=_cellar_id(data, call.data.get("cellar")),
            count=call.data["count"],
        )
        bottles = {b["id"]: b for b in (*data["bottles"], *data["loose_bottles"])}
        return {
            **result,
            "picks": [
                {**describe(data, bottles[pick["bottle_id"]]), **pick} for pick in result["picks"]
            ],
        }

    hass.services.async_register(DOMAIN, SERVICE_REBUILD_READY, handle_rebuild_ready)
    hass.services.async_register(
        DOMAIN, SERVICE_ADD_BOTTLE, handle_add, ADD_SCHEMA, SupportsResponse.OPTIONAL
    )
    hass.services.async_register(DOMAIN, SERVICE_CONSUME_BOTTLE, handle_consume, CONSUME_SCHEMA)
    hass.services.async_register(DOMAIN, SERVICE_MOVE_BOTTLE, handle_move, MOVE_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_GET_BOTTLES, handle_get, GET_SCHEMA, SupportsResponse.ONLY
    )
    hass.services.async_register(
        DOMAIN, SERVICE_RECOMMEND, handle_recommend, RECOMMEND_SCHEMA, SupportsResponse.ONLY
    )
