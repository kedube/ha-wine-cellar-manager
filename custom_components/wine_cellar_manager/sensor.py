"""Sensors for Wine Cellar Manager."""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime
from typing import Any

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_time_change
from homeassistant.helpers.typing import StateType
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PLACE_ORDERED
from .drinking import STAGES_READY, drink_stage, group_wines, wine_title
from .entity import WineCellarEntity, async_add_cellar_entities
from .storage import local_day

# How many wines a sensor lists in its attributes.
MAX_LISTED = 25


def bottles_at_hand(data: dict[str, Any]) -> list[dict[str, Any]]:
    """The bottles that could be opened: all but those still to be delivered."""
    return [
        *data["bottles"],
        *(b for b in data["loose_bottles"] if b["place"] != PLACE_ORDERED),
    ]


def capacity(cellar: dict[str, Any]) -> int:
    """The number of slots of a cellar, taken or free."""
    return sum(shelf["capacity_front"] + shelf["capacity_back"] for shelf in cellar["shelves"])


def where_text(data: dict[str, Any], bottle: dict[str, Any]) -> str:
    """Where a bottle is: "Kitchen, Reds", or the note about a place elsewhere."""
    for cellar in data["cellars"]:
        if cellar["id"] == bottle["cellar_id"]:
            shelf = next((s["name"] for s in cellar["shelves"] if s["id"] == bottle["shelf_id"]), "")
            return f"{cellar['name']}, {shelf}" if shelf else cellar["name"]
    return bottle["place_note"]


def _at_stage(*stages: str) -> Callable[[dict[str, Any]], list[dict[str, Any]]]:
    def _bottles(data: dict[str, Any]) -> list[dict[str, Any]]:
        year = dt_util.now().year
        return sorted(
            (b for b in bottles_at_hand(data) if drink_stage(b, year) in stages),
            key=lambda b: (b["aging_end_year"] or 9999, b["wine_name"]),
        )

    return _bottles


def _drunk_this_year(data: dict[str, Any]) -> int:
    year = dt_util.now().year
    return sum(
        1
        for b in data["consumed_bottles"]
        # Entries from before the journal had reasons have none.
        if b["consumed_reason"] in ("", "drank") and local_day(b["consumed_at"])[:4] == str(year)
    )


@dataclass(frozen=True, kw_only=True)
class WineSensorDescription(SensorEntityDescription):
    """A sensor about all cellars: a value, or the bottles it counts and lists."""

    value: Callable[[dict[str, Any]], StateType] | None = None
    bottles: Callable[[dict[str, Any]], list[dict[str, Any]]] | None = None


SENSORS = (
    WineSensorDescription(
        key="wine_stock_status",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda data: len(data["bottles"]),
    ),
    WineSensorDescription(
        key="total_cellar_capacity",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda data: sum(capacity(cellar) for cellar in data["cellars"]),
    ),
    WineSensorDescription(
        key="ready_to_drink",
        state_class=SensorStateClass.MEASUREMENT,
        bottles=_at_stage(*STAGES_READY),
    ),
    WineSensorDescription(
        key="drink_soon", state_class=SensorStateClass.MEASUREMENT, bottles=_at_stage("soon")
    ),
    WineSensorDescription(
        key="past_window", state_class=SensorStateClass.MEASUREMENT, bottles=_at_stage("past")
    ),
    WineSensorDescription(
        key="too_young", state_class=SensorStateClass.MEASUREMENT, bottles=_at_stage("young")
    ),
    WineSensorDescription(
        key="cellar_value",
        device_class=SensorDeviceClass.MONETARY,
        state_class=SensorStateClass.TOTAL,
        suggested_display_precision=0,
        value=lambda data: round(sum(b["price"] or 0 for b in bottles_at_hand(data)), 2),
    ),
    WineSensorDescription(
        key="bottles_elsewhere",
        state_class=SensorStateClass.MEASUREMENT,
        value=lambda data: len(data["loose_bottles"]),
    ),
    WineSensorDescription(
        key="drunk_this_year",
        # Not a total: undoing one lowers it.
        state_class=SensorStateClass.MEASUREMENT,
        value=_drunk_this_year,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the sensors about all cellars, and those of each one."""
    data = await hass.data[DOMAIN][config_entry.entry_id]["store"].async_get_cached()
    async_add_entities(WineSensor(config_entry, data, description) for description in SENSORS)
    async_add_cellar_entities(
        hass,
        config_entry,
        async_add_entities,
        data,
        lambda cellar, payload: [
            CellarSensor(config_entry, payload, key, cellar) for key in ("bottles", "free_slots")
        ],
    )


class WineSensor(WineCellarEntity, SensorEntity):
    """A sensor about all cellars."""

    entity_description: WineSensorDescription
    # A list of wines changes often and is only of interest now.
    _unrecorded_attributes = frozenset({"wines"})

    def __init__(
        self, entry: ConfigEntry, data: dict[str, Any], description: WineSensorDescription
    ) -> None:
        """Initialize the sensor."""
        super().__init__(entry, data, description.key)
        self.entity_description = description
        self._found = description.bottles(data) if description.bottles else []

    async def async_added_to_hass(self) -> None:
        """Follow the changes, and the turn of the year: the stages go by it."""
        await super().async_added_to_hass()

        @callback
        def _at_midnight(_now: datetime) -> None:
            self._handle_data()
            self.async_write_ha_state()

        self.async_on_remove(
            async_track_time_change(self.hass, _at_midnight, hour=0, minute=0, second=5)
        )

    @callback
    def _handle_data(self) -> None:
        if self.entity_description.bottles:
            self._found = self.entity_description.bottles(self.data)

    @property
    def native_unit_of_measurement(self) -> str | None:
        """The currency of a value."""
        if self.device_class is SensorDeviceClass.MONETARY:
            return self.hass.config.currency
        return None

    @property
    def native_value(self) -> StateType:
        """The value, or the number of bottles."""
        if self.entity_description.value:
            return self.entity_description.value(self.data)
        return len(self._found)

    @property
    def extra_state_attributes(self) -> dict[str, Any] | None:
        """The wines behind the number, the most urgent first."""
        if not self.entity_description.bottles:
            return None
        return {
            "wines": [
                {
                    "wine": wine_title(wine[0]),
                    "bottles": len(wine),
                    "until": wine[0]["aging_end_year"],
                    "where": where_text(self.data, wine[0]),
                }
                for wine in group_wines(self._found)[:MAX_LISTED]
            ]
        }


class CellarSensor(WineCellarEntity, SensorEntity):
    """The bottles, or the free slots, of one cellar."""

    _attr_state_class = SensorStateClass.MEASUREMENT

    @property
    def available(self) -> bool:
        """Until its cellar is deleted."""
        return self.cellar is not None

    @property
    def native_value(self) -> StateType:
        """The number of bottles or free slots."""
        if (cellar := self.cellar) is None:
            return None
        count = sum(1 for b in self.data["bottles"] if b["cellar_id"] == self.cellar_id)
        return count if self.translation_key == "bottles" else capacity(cellar) - count
