"""Whether a cellar's temperature and humidity are right for wine."""
from __future__ import annotations

import math
from typing import Any

from homeassistant.const import ATTR_UNIT_OF_MEASUREMENT, UnitOfTemperature
from homeassistant.core import HomeAssistant
from homeassistant.util.unit_conversion import TemperatureConverter

from .const import DEFAULT_CLIMATE

KINDS = ("temperature", "humidity")


def limits(cellar: dict[str, Any], kind: str) -> tuple[float, float]:
    """The lowest and highest value that is right, in °C or %."""
    low, high = (
        cellar[key] if cellar.get(key) is not None else DEFAULT_CLIMATE[key]
        for key in (f"{kind}_min", f"{kind}_max")
    )
    return low, high


def reading(hass: HomeAssistant, cellar: dict[str, Any], kind: str) -> float | None:
    """What a cellar's sensor shows now, in °C or %; None when it shows nothing."""
    state = hass.states.get(cellar.get(f"{kind}_entity") or "sensor.none")
    try:
        value = float(state.state) if state else math.nan
    except ValueError:
        return None
    if not math.isfinite(value):
        return None
    if kind == "temperature":
        unit = state.attributes.get(ATTR_UNIT_OF_MEASUREMENT)
        if unit in (UnitOfTemperature.FAHRENHEIT, UnitOfTemperature.KELVIN):
            value = TemperatureConverter.convert(value, unit, UnitOfTemperature.CELSIUS)
    return value


def problems(hass: HomeAssistant, cellar: dict[str, Any]) -> list[str] | None:
    """What is wrong: too_warm, too_cold, too_dry, too_damp. None when nothing is known."""
    found = []
    known = False
    for kind, (below, above) in (
        ("temperature", ("too_cold", "too_warm")),
        ("humidity", ("too_dry", "too_damp")),
    ):
        if (value := reading(hass, cellar, kind)) is None:
            continue
        known = True
        low, high = limits(cellar, kind)
        if value < low:
            found.append(below)
        elif value > high:
            found.append(above)
    return found if known else None
