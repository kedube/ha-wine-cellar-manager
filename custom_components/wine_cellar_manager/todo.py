"""The wish list, as a Home Assistant to-do list."""
from __future__ import annotations

from typing import Any

from homeassistant.components.todo import (
    TodoItem,
    TodoItemStatus,
    TodoListEntity,
    TodoListEntityFeature,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import DOMAIN
from .drinking import wine_title
from .entity import WineCellarEntity


async def async_setup_entry(
    hass: HomeAssistant,
    config_entry: ConfigEntry,
    async_add_entities: AddEntitiesCallback,
) -> None:
    """Set up the wish list."""
    store = hass.data[DOMAIN][config_entry.entry_id]["store"]
    async_add_entities([WishList(config_entry, await store.async_get_cached(), store)])


def _summary(wish: dict[str, Any]) -> str:
    title = wine_title(wish)
    return f"{title} (×{wish['quantity']})" if wish["quantity"] > 1 else title


class WishList(WineCellarEntity, TodoListEntity):
    """The wines to buy. A bought one is ticked off."""

    _attr_supported_features = (
        TodoListEntityFeature.CREATE_TODO_ITEM
        | TodoListEntityFeature.UPDATE_TODO_ITEM
        | TodoListEntityFeature.DELETE_TODO_ITEM
        | TodoListEntityFeature.SET_DESCRIPTION_ON_ITEM
    )

    def __init__(self, entry: ConfigEntry, data: dict[str, Any], store: Any) -> None:
        """Initialize the list."""
        super().__init__(entry, data, "wish_list")
        self._store = store

    @property
    def todo_items(self) -> list[TodoItem]:
        """The wines on the list."""
        return [
            TodoItem(
                uid=wish["id"],
                summary=_summary(wish),
                description=wish["notes"] or None,
                status=TodoItemStatus.COMPLETED if wish["done"] else TodoItemStatus.NEEDS_ACTION,
            )
            for wish in self.data["wishlist"]
        ]

    async def _async_save(self, wish_id: str | None, changes: dict[str, Any]) -> None:
        try:
            await self._store.async_save_wish(wish_id, changes)
        except ValueError as err:
            raise ServiceValidationError(str(err)) from err

    async def async_create_todo_item(self, item: TodoItem) -> None:
        """Add a wine, by what was typed or said."""
        await self._async_save(None, {
            "wine_name": item.summary or "",
            "notes": item.description or "",
            "done": item.status == TodoItemStatus.COMPLETED,
        })

    async def async_update_todo_item(self, item: TodoItem) -> None:
        """Tick a wine off, or change its name or note."""
        wish = next((w for w in self.data["wishlist"] if w["id"] == item.uid), None)
        changes: dict[str, Any] = {
            "done": item.status == TodoItemStatus.COMPLETED,
            "notes": item.description or "",
        }
        if wish is None or item.summary != _summary(wish):
            # The new text says it all: producer, vintage and number too.
            changes |= {
                "wine_name": item.summary or "", "producer": "", "vintage": None, "quantity": 1,
            }
        await self._async_save(item.uid, changes)

    async def async_delete_todo_items(self, uids: list[str]) -> None:
        """Take wines off the list."""
        await self._store.async_delete_wishes(uids)
