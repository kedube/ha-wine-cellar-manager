"""When a bottle is at its best."""
from __future__ import annotations

from typing import Any

# young: the window has not started; ready: inside it; peak: inside the peak
# years, when they are known; soon: after those, or the window's last year;
# past: the window has ended; none: one of its years is missing.
STAGES = ("young", "ready", "peak", "soon", "past", "none")

# Good to open now, and those among them that should not wait.
STAGES_READY = ("ready", "peak", "soon")
STAGES_HURRY = ("soon", "past")


def drink_stage(bottle: dict[str, Any], year: int) -> str:
    """The drinking stage of a bottle in a year; one of STAGES."""
    start = bottle.get("aging_start_year")
    end = bottle.get("aging_end_year")
    if start is None or end is None:
        return "none"
    if year < start:
        return "young"
    if year > end:
        return "past"
    peak_start = bottle.get("peak_start_year")
    peak_end = bottle.get("peak_end_year")
    if year == end or (peak_end is not None and year > peak_end):
        return "soon"
    if (peak_start is not None or peak_end is not None) and year >= (peak_start or start):
        return "peak"
    return "ready"


def wine_title(bottle: dict[str, Any]) -> str:
    """How a wine is named in a message: "Fontanafredda Barolo 2017"."""
    name = str(bottle.get("wine_name") or "").strip()
    producer = str(bottle.get("producer") or "").strip()
    if producer and producer.lower() not in name.lower():
        name = f"{producer} {name}"
    vintage = bottle.get("vintage")
    return f"{name} {vintage}" if vintage and str(vintage) not in name else name


def group_wines(bottles: list[dict[str, Any]]) -> list[list[dict[str, Any]]]:
    """The bottles, those of the same wine together, in the order given."""
    groups: dict[tuple, list[dict[str, Any]]] = {}
    for bottle in bottles:
        key = (
            str(bottle.get("wine_name") or "").strip().lower(),
            str(bottle.get("producer") or "").strip().lower(),
            bottle.get("vintage"),
            bottle.get("size_ml"),
        )
        groups.setdefault(key, []).append(bottle)
    return list(groups.values())
