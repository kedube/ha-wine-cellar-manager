"""What the entities have in common, and the devices they belong to."""
from __future__ import annotations

from collections.abc import Callable
from typing import Any

from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers.device_registry import DeviceEntryType, DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.translation import async_get_translations

from .const import DOMAIN, SIGNAL_DATA_CHANGED


def cellar_device_id(entry: ConfigEntry, cellar_id: str) -> tuple[str, str]:
    """What identifies a cellar's device."""
    return (DOMAIN, f"{entry.entry_id}_{cellar_id}")


@callback
def async_sync_devices(hass: HomeAssistant, entry: ConfigEntry, data: dict[str, Any]) -> None:
    """Add, rename and remove the devices of the cellars, as the cellars are.

    A removed device takes its entities with it.
    """
    registry = dr.async_get(hass)
    hub = registry.async_get_or_create(
        config_entry_id=entry.entry_id,
        identifiers={(DOMAIN, entry.entry_id)},
        name=entry.title,
        manufacturer="Wine Cellar Manager",
        entry_type=DeviceEntryType.SERVICE,
    )
    for cellar in data["cellars"]:
        device = registry.async_get_or_create(
            config_entry_id=entry.entry_id,
            identifiers={cellar_device_id(entry, cellar["id"])},
            name=cellar["name"],
            manufacturer="Wine Cellar Manager",
            entry_type=DeviceEntryType.SERVICE,
        )
        if device.via_device_id != hub.id:
            registry.async_update_device(device.id, via_device_id=hub.id)
    names = {cellar_device_id(entry, c["id"]): c["name"] for c in data["cellars"]}
    names[(DOMAIN, entry.entry_id)] = entry.title
    for device in dr.async_entries_for_config_entry(registry, entry.entry_id):
        name = next((names[key] for key in device.identifiers if key in names), None)
        if name is None:
            registry.async_remove_device(device.id)
        elif device.name != name:
            registry.async_update_device(device.id, name=name)


@callback
def async_add_cellar_entities(
    hass: HomeAssistant,
    entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
    data: dict[str, Any],
    make: Callable[[dict[str, Any], dict[str, Any]], list[Entity]],
) -> None:
    """Add the entities of each cellar, now and whenever a cellar is added.

    make gives the entities a cellar should have; those already added are
    skipped, by their unique ID.
    """
    added: set[str] = set()

    @callback
    def _add(payload: dict[str, Any]) -> None:
        wanted = [entity for cellar in payload["cellars"] for entity in make(cellar, payload)]
        new = [entity for entity in wanted if entity.unique_id not in added]
        # Never taken off: an entity stays, unavailable, while its cellar has no sensor.
        added.update(entity.unique_id for entity in wanted)
        if new:
            async_add_entities(new)

    _add(data)
    entry.async_on_unload(async_dispatcher_connect(hass, SIGNAL_DATA_CHANGED, _add))


async def async_texts(hass: HomeAssistant) -> Callable[..., str]:
    """A function giving this integration's texts in the language of Home Assistant.

    For messages and calendar entries, which Home Assistant does not translate.
    """
    texts = await async_get_translations(hass, hass.config.language, "common", {DOMAIN})

    def _text(key: str, **values: Any) -> str:
        text = texts.get(f"component.{DOMAIN}.common.{key}", key)
        for name, value in values.items():
            text = text.replace(f"{{{name}}}", str(value))
        return text

    return _text


class WineCellarEntity(Entity):
    """An entity kept up to date by the store: it hands out the data after each save."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(
        self,
        entry: ConfigEntry,
        data: dict[str, Any],
        key: str,
        cellar: dict[str, Any] | None = None,
    ) -> None:
        """key names the entity; cellar is given for those about one cellar."""
        self.entry = entry
        self.data = data
        self.cellar_id = cellar["id"] if cellar else ""
        self._attr_translation_key = key
        hub = (DOMAIN, entry.entry_id)
        if cellar:
            self._attr_unique_id = f"{entry.entry_id}_{cellar['id']}_{key}"
            self._attr_device_info = DeviceInfo(
                identifiers={cellar_device_id(entry, cellar["id"])},
                name=cellar["name"],
                manufacturer="Wine Cellar Manager",
                entry_type=DeviceEntryType.SERVICE,
            )
        else:
            self._attr_unique_id = f"{entry.entry_id}_{key}"
            self._attr_device_info = DeviceInfo(
                identifiers={hub},
                name=entry.title,
                manufacturer="Wine Cellar Manager",
                entry_type=DeviceEntryType.SERVICE,
            )

    @property
    def cellar(self) -> dict[str, Any] | None:
        """The cellar it is about, or None once that is deleted."""
        return next((c for c in self.data["cellars"] if c["id"] == self.cellar_id), None)

    async def async_added_to_hass(self) -> None:
        """Follow the changes."""

        @callback
        def _on_data_changed(data: dict[str, Any]) -> None:
            self.data = data
            self._handle_data()
            self.async_write_ha_state()

        self.async_on_remove(
            async_dispatcher_connect(self.hass, SIGNAL_DATA_CHANGED, _on_data_changed)
        )

    @callback
    def _handle_data(self) -> None:
        """Take over new data, before the state is written."""
