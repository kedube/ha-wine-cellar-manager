"""Helpers shared by the tests."""
from __future__ import annotations

from pathlib import Path

try:
    from pytest_homeassistant.common import MockConfigEntry
except ImportError:
    # The minimum-version CI job runs an older Home Assistant, whose test
    # package still had its former name.
    from pytest_homeassistant_custom_component.common import MockConfigEntry

__all__ = ["MockConfigEntry"]

DOMAIN = "wine_cellar_manager"
LABELS = "/api/wine_cellar_manager/label/"


async def open_options(hass, entry, step: str = "ai") -> dict:
    """Open the options and choose a form from the menu; return that form."""
    menu = await hass.config_entries.options.async_init(entry.entry_id)
    return await hass.config_entries.options.async_configure(menu["flow_id"], {"next_step_id": step})


async def add_cellar(ws) -> str:
    """Create a cellar with one six-bottle shelf "s1"; return its id."""
    await ws(type="save_cellar", name="C", shelves=[{"id": "s1", "capacity_front": 6}])
    data = await ws(type="data")
    return data["cellars"][0]["id"]


async def save_bottle(ws, cellar: str, position: int, **fields) -> dict:
    """Save a bottle at a front position of shelf "s1"; return it as stored."""
    await ws(type="save_bottle", cellar_id=cellar, shelf_id="s1", lane="front", position=position, **fields)
    data = await ws(type="data")
    return next(b for b in data["bottles"] if b["position"] == position)


def add_photo(labels_dir: Path, name: str) -> str:
    """Write a small JPEG-looking file, as if uploaded; return its URL."""
    (labels_dir / name).write_bytes(b"\xff\xd8\xff" + name.encode())
    return LABELS + name


def photo_exists(labels_dir: Path, url: str) -> bool:
    """Whether the file behind a label photo's URL is on disk."""
    return (labels_dir / url[len(LABELS):]).is_file()
