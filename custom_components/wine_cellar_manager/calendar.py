"""A calendar of when wines are ready, run out, or should be delivered."""
from __future__ import annotations

from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.components.calendar import CalendarEntity, CalendarEvent
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.util import dt as dt_util

from .const import DOMAIN, PLACE_ORDERED
from .drinking import group_wines, wine_title
from .entity import WineCellarEntity, async_texts
from .sensor import bottles_at_hand, where_text


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the calendar."""
    data = await hass.data[DOMAIN][config_entry.entry_id]["store"].async_get_cached()
    async_add_entities([WineCalendar(config_entry, data, await async_texts(hass))])


class WineCalendar(WineCellarEntity, CalendarEntity):
    """The years of the drinking windows, as days: they begin on January 1."""

    def __init__(
        self, entry: ConfigEntry, data: dict[str, Any], text: Callable[..., str]
    ) -> None:
        """Initialize the calendar."""
        super().__init__(entry, data, "drinking_windows")
        self._text = text

    def _events(self) -> list[CalendarEvent]:
        """Every event there is, in order. Bottles of the same wine share theirs."""
        found: list[tuple[date, str, list[dict[str, Any]]]] = []
        for wine in group_wines(bottles_at_hand(self.data)):
            # Bottles of one wine can have different windows.
            for key, field in (
                ("calendar_ready", "aging_start_year"),
                ("calendar_peak", "peak_start_year"),
                ("calendar_last_year", "aging_end_year"),
            ):
                by_year: dict[int, list[dict[str, Any]]] = {}
                for bottle in wine:
                    year = bottle[field]
                    if year is None or not 1900 <= year <= 2200:
                        continue
                    if field == "aging_end_year" and year == bottle["aging_start_year"]:
                        continue  # one event for a window of one year
                    by_year.setdefault(year, []).append(bottle)
                found += [(date(year, 1, 1), key, same) for year, same in by_year.items()]
        ordered = [
            b for b in self.data["loose_bottles"]
            if b["place"] == PLACE_ORDERED and b["expected_at"]
        ]
        by_day: dict[str, list[dict[str, Any]]] = {}
        for bottle in ordered:
            by_day.setdefault(bottle["expected_at"], []).append(bottle)
        for day, bottles in by_day.items():
            found += [
                (date.fromisoformat(day), "calendar_delivery", wine) for wine in group_wines(bottles)
            ]

        events = []
        for day, key, wine in sorted(found, key=lambda item: item[0]):
            title = wine_title(wine[0])
            if len(wine) > 1:
                title = f"{title} (×{len(wine)})"
            places = dict.fromkeys(filter(None, (where_text(self.data, b) for b in wine)))
            events.append(CalendarEvent(
                start=day,
                end=day + timedelta(days=1),
                summary=self._text(key, wine=title),
                location="; ".join(places) or None,
                uid=f"{key}_{day.year}_{wine[0]['id']}",
            ))
        return events

    @property
    def event(self) -> CalendarEvent | None:
        """The current or next event."""
        today = dt_util.now().date()
        return next((event for event in self._events() if event.end > today), None)

    async def async_get_events(
        self, hass: HomeAssistant, start_date: datetime, end_date: datetime
    ) -> list[CalendarEvent]:
        """The events of a period."""
        first = dt_util.as_local(start_date).date()
        # A period that ends at midnight does not include the day it ends on.
        last = dt_util.as_local(end_date - timedelta(seconds=1)).date()
        return [event for event in self._events() if event.end > first and event.start <= last]
