"""A binary sensor per cellar with a thermometer: whether its climate is wrong."""
from __future__ import annotations

from typing import Any

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, Event, HomeAssistant, callback
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_track_state_change_event

from .climate_watch import KINDS, problems
from .const import DOMAIN
from .entity import WineCellarEntity, async_add_cellar_entities


def _sources(cellar: dict[str, Any] | None) -> list[str]:
    return [cellar[f"{kind}_entity"] for kind in KINDS if cellar and cellar[f"{kind}_entity"]]


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the sensor of each cellar that has a thermometer or hygrometer."""
    data = await hass.data[DOMAIN][config_entry.entry_id]["store"].async_get_cached()
    async_add_cellar_entities(
        hass,
        config_entry,
        async_add_entities,
        data,
        lambda cellar, payload: (
            [CellarClimateProblem(config_entry, payload, "climate_problem", cellar)]
            if _sources(cellar)
            else []
        ),
    )


class CellarClimateProblem(WineCellarEntity, BinarySensorEntity):
    """On while a cellar is too warm, cold, dry or damp."""

    _attr_device_class = BinarySensorDeviceClass.PROBLEM
    _watched: list[str] | None = None
    _stop_watching: CALLBACK_TYPE | None = None

    async def async_added_to_hass(self) -> None:
        """Follow the cellar's settings and its sensors."""
        await super().async_added_to_hass()
        self._handle_data()

    async def async_will_remove_from_hass(self) -> None:
        """Stop following the sensors."""
        if self._stop_watching:
            self._stop_watching()
            self._stop_watching = None

    @callback
    def _handle_data(self) -> None:
        sources = _sources(self.cellar)
        if sources == self._watched:
            return
        self._watched = sources
        if self._stop_watching:
            self._stop_watching()
            self._stop_watching = None
        if sources:
            self._stop_watching = async_track_state_change_event(
                self.hass, sources, self._on_reading
            )

    @callback
    def _on_reading(self, _event: Event) -> None:
        self.async_write_ha_state()

    @property
    def available(self) -> bool:
        """While at least one of its sensors shows a value."""
        cellar = self.cellar
        return cellar is not None and problems(self.hass, cellar) is not None

    @property
    def is_on(self) -> bool | None:
        """Whether something is wrong."""
        return bool(problems(self.hass, self.cellar)) if self.cellar else None

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """What is wrong."""
        return {"problems": (problems(self.hass, self.cellar) or []) if self.cellar else []}
