"""Messages about bottles to drink soon, and about a cellar's climate."""
from __future__ import annotations

import logging
from collections.abc import Callable
from datetime import date, datetime, timedelta
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.event import (
    async_track_time_change,
    async_track_time_interval,
)
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util
from homeassistant.util.unit_conversion import TemperatureConverter

from .climate_watch import problems, reading
from .const import DOMAIN, OPTION_CLIMATE_ALERTS, OPTION_NOTIFY, OPTION_REMINDER
from .drinking import drink_stage, group_wines, wine_title
from .entity import async_texts
from .sensor import bottles_at_hand
from .storage import WineCellarStore

_LOGGER = logging.getLogger(__name__)

REMINDER_HOUR = 10
# How many wines a message names.
MAX_NAMED = 5
# A door left open for a moment is no reason for a message.
CLIMATE_DELAY = timedelta(minutes=30)
CLIMATE_CHECK = timedelta(minutes=5)


async def async_notify(
    hass: HomeAssistant, targets: list[str], title: str, message: str, tag: str
) -> None:
    """Send a message to the chosen notify actions, or show it in Home Assistant.

    A later message with the same tag replaces it there.
    """
    sent = False
    for target in targets:
        service = target.removeprefix("notify.")
        if not hass.services.has_service("notify", service):
            _LOGGER.warning("notify.%s no longer exists; choose another one in the options", service)
            continue
        try:
            await hass.services.async_call(
                "notify", service, {"title": title, "message": message}, blocking=True
            )
            sent = True
        except Exception:
            _LOGGER.exception("Could not send a message with notify.%s", service)
    if not sent:
        await hass.services.async_call(
            "persistent_notification",
            "create",
            {"title": title, "message": message, "notification_id": f"{DOMAIN}_{tag}"},
            blocking=True,
        )


def _period(how_often: str, today: date) -> str:
    """The week or month a day is in: one message is sent in each."""
    if how_often == "weekly":
        year, week, _ = today.isocalendar()
        return f"{year}-W{week:02}"
    return f"{today:%Y-%m}"


def reminder_message(data: dict[str, Any], text: Callable[..., str], year: int) -> str:
    """The reminder, or "" when no bottle needs attention."""
    lines = []
    for stage in ("soon", "past"):
        bottles = sorted(
            (b for b in bottles_at_hand(data) if drink_stage(b, year) == stage),
            key=lambda b: b["aging_end_year"],
        )
        if not bottles:
            continue
        wines = group_wines(bottles)
        names = [
            wine_title(wine[0]) + (f" (×{len(wine)})" if len(wine) > 1 else "")
            for wine in wines[:MAX_NAMED]
        ]
        if len(wines) > MAX_NAMED:
            names.append(text("reminder_more", n=len(wines) - MAX_NAMED))
        lines.append(f"{text(f'reminder_{stage}')} {', '.join(names)}")
    return "\n".join(lines)


async def async_setup_reminders(
    hass: HomeAssistant, entry: ConfigEntry, store: WineCellarStore
) -> None:
    """Send the messages that the options ask for, until the entry unloads."""
    text = await async_texts(hass)
    targets = list(entry.options.get(OPTION_NOTIFY) or [])

    if (how_often := entry.options.get(OPTION_REMINDER, "off")) != "off":
        # Remembered, so that a restart neither repeats a reminder nor skips
        # one: it is sent on the first day of the period that sees 10 o'clock.
        sent_store: Store[dict[str, str]] = Store(hass, 1, f"{DOMAIN}.reminders")

        async def _remind(now: datetime) -> None:
            period = _period(how_often, dt_util.as_local(now).date())
            sent = await sent_store.async_load() or {}
            if sent.get("period") == period:
                return
            message = reminder_message(await store.async_get_cached(), text, dt_util.now().year)
            if message:
                await async_notify(hass, targets, text("reminder_title"), message, "reminder")
            await sent_store.async_save({"period": period})

        entry.async_on_unload(
            async_track_time_change(hass, _remind, hour=REMINDER_HOUR, minute=0, second=0)
        )

    if entry.options.get(OPTION_CLIMATE_ALERTS):
        entry.async_on_unload(_watch_climate(hass, store, text, targets))


def _kind(problem: str) -> str:
    return "temperature" if problem in ("too_warm", "too_cold") else "humidity"


@callback
def _watch_climate(
    hass: HomeAssistant, store: WineCellarStore, text: Callable[..., str], targets: list[str]
) -> CALLBACK_TYPE:
    """Say when a cellar has been too warm, cold, dry or damp for half an hour."""
    since: dict[tuple[str, str], datetime] = {}
    told: set[tuple[str, str]] = set()

    async def _check(now: datetime) -> None:
        data = await store.async_get_cached()
        wrong = {}
        for cellar in data["cellars"]:
            # What was wrong may still be while its sensor is silent.
            wrong |= {
                key: None
                for key in since
                if key[0] == cellar["id"]
                and cellar[f"{_kind(key[1])}_entity"]
                and reading(hass, cellar, _kind(key[1])) is None
            }
            wrong |= {(cellar["id"], problem): cellar for problem in problems(hass, cellar) or []}
        for key in [key for key in since if key not in wrong]:
            del since[key]
            told.discard(key)
        for key, cellar in wrong.items():
            started = since.setdefault(key, now)
            if cellar is None or key in told or now - started < CLIMATE_DELAY:
                continue
            kind = _kind(key[1])
            if (value := reading(hass, cellar, kind)) is None:
                continue  # silent since, while another message was sent
            told.add(key)
            if kind == "temperature":
                unit = hass.config.units.temperature_unit
                shown = f"{TemperatureConverter.convert(value, '°C', unit):.1f} {unit}"
            else:
                shown = f"{value:.0f} %"
            await async_notify(
                hass,
                targets,
                text("climate_title", cellar=cellar["name"]),
                text(f"climate_{key[1]}", cellar=cellar["name"], value=shown),
                f"climate_{key[0]}_{kind}",
            )

    return async_track_time_interval(hass, _check, CLIMATE_CHECK)
