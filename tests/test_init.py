"""Setup, reload, unload, and the change notifications."""
from __future__ import annotations

import json
from unittest.mock import patch

import pytest
from homeassistant.components.websocket_api.const import DOMAIN as WS_DOMAIN
from homeassistant.config_entries import ConfigEntryState
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import HomeAssistantError, ServiceValidationError

from .common import DOMAIN, MockConfigEntry, add_cellar, save_bottle


async def test_websocket_commands(hass: HomeAssistant, entry) -> None:
    """Only the commands the card uses are registered."""
    commands = {key.split("/", 1)[1] for key in hass.data[WS_DOMAIN] if key.startswith(f"{DOMAIN}/")}
    assert commands == {
        "data",
        "subscribe",
        "save_cellar",
        "reorder_cellars",
        "delete_cellar",
        "save_bottle",
        "consume_bottle",
        "restore_consumed_bottle",
        "delete_bottle",
        "move_bottle",
        "swap_bottles",
        "upload_label_image",
        "unified_analyze",
        "replace_label_images",
        "find_label_pictures",
        "consume_bottles",
        "update_bottles",
        "move_bottles",
        "delete_bottles",
        "update_consumed",
        "save_wish",
        "delete_wish",
        "save_taste",
        "recommend",
        "import",
    }


async def test_service_survives_options_reload(hass: HomeAssistant, entry) -> None:
    """Changing the options reloads the entry; the service must stay."""
    assert hass.services.has_service(DOMAIN, "rebuild_ready")
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        hass.config_entries.async_update_entry(entry, options={**entry.options, "gemini_api_key": "k"})
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED
    assert hass.services.has_service(DOMAIN, "rebuild_ready")


async def test_load_error_does_not_wipe_data(hass: HomeAssistant, dependencies, hass_storage) -> None:
    """A read error retries setup instead of starting empty and saving over the file."""
    stored = {
        "version": 2,
        "cellars": [{"id": "c", "name": "Keep me", "shelves": []}],
        "bottles": [],
        "consumed_bottles": [],
    }
    hass_storage[f"{DOMAIN}.data"] = {"version": 2, "minor_version": 1, "key": f"{DOMAIN}.data", "data": stored}
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={"title": "C"}, options={})
    entry.add_to_hass(hass)
    with (
        patch("custom_components.wine_cellar_manager.add_extra_js_url"),
        patch("homeassistant.helpers.storage.Store.async_load", side_effect=HomeAssistantError("disk")),
    ):
        await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.SETUP_RETRY
    assert hass_storage[f"{DOMAIN}.data"]["data"]["cellars"][0]["name"] == "Keep me"


async def test_ws_reports_unloaded_entry(hass: HomeAssistant, entry, hass_ws_client) -> None:
    client = await hass_ws_client(hass)
    await hass.config_entries.async_unload(entry.entry_id)
    await client.send_json_auto_id({"type": f"{DOMAIN}/data"})
    reply = await client.receive_json()
    assert not reply["success"]
    assert reply["error"]["code"] == "no_entry"


async def test_change_event_is_small_and_sensors_update(hass: HomeAssistant, ws) -> None:
    """The recorder stores event data, so the event must not carry the whole cellar."""
    events = []
    hass.bus.async_listen(f"{DOMAIN}_data_changed", events.append)
    cellar = await add_cellar(ws)
    await save_bottle(ws, cellar, 1, wine_name="A", notes="x" * 5000)
    await hass.async_block_till_done()
    assert events
    assert all(len(json.dumps(dict(event.data))) < 500 for event in events)
    states = {state.attributes.get("friendly_name"): state.state for state in hass.states.async_all("sensor")}
    assert states["Cellar Wine stock status"] == "1"
    assert states["Cellar Total cellar capacity"] == "6"


async def test_read_only_user_can_read_but_not_change(
    hass: HomeAssistant, ws, hass_ws_client, hass_read_only_access_token
) -> None:
    cellar = await add_cellar(ws)
    client = await hass_ws_client(hass, hass_read_only_access_token)

    async def send(**msg):
        msg["type"] = f"{DOMAIN}/{msg['type']}"
        await client.send_json_auto_id(msg)
        return await client.receive_json()

    assert (await send(type="data"))["success"]
    for msg in (
        {"type": "delete_cellar", "cellar_id": cellar},
        {"type": "upload_label_image", "filename": "a.jpg", "data_base64": "/9j/4AAQ"},
        {"type": "unified_analyze", "barcode": "123"},
        {"type": "replace_label_images", "photos": {}},
        {"type": "find_label_pictures", "wine": {"wine_name": "Margaux"}},
    ):
        reply = await send(**msg)
        assert not reply["success"], msg["type"]
        assert reply["error"]["code"] == "unauthorized", msg["type"]
    assert (await ws(type="data"))["cellars"], "the cellar was deleted"


async def test_unexpected_error_is_logged_not_sent(
    hass: HomeAssistant, ws, hass_ws_client, caplog
) -> None:
    cellar = await add_cellar(ws)
    bottle = await save_bottle(ws, cellar, 1, wine_name="A")
    client = await hass_ws_client(hass)
    with patch(
        "custom_components.wine_cellar_manager.storage.WineCellarStore.async_delete_bottle",
        side_effect=OSError(5, "Input/output error", "/srv/ha/.storage/secret"),
    ):
        await client.send_json_auto_id({"type": f"{DOMAIN}/delete_bottle", "bottle_id": bottle["id"]})
        reply = await client.receive_json()
    assert reply["error"]["code"] == "delete_failed"
    assert "/srv/ha" not in reply["error"]["message"]
    assert "/srv/ha" in caplog.text


async def test_unused_upload_is_swept_at_startup(hass: HomeAssistant, dependencies, labels_dir) -> None:
    import os
    import time

    orphan = labels_dir / "label_1700000000_0000000a.jpg"
    orphan.write_bytes(b"\xff\xd8\xff")
    old = time.time() - 2 * 86400
    os.utime(orphan, (old, old))

    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={"title": "C"}, options={})
    entry.add_to_hass(hass)
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert not orphan.exists()


async def test_subscription_reports_each_change(
    hass: HomeAssistant, ws, hass_ws_client, hass_read_only_access_token
) -> None:
    """Every open card hears of a change made elsewhere, read-only users' too."""
    client = await hass_ws_client(hass, hass_read_only_access_token)
    await client.send_json_auto_id({"type": f"{DOMAIN}/subscribe"})
    assert (await client.receive_json())["success"]
    first = (await client.receive_json())["event"]["revision"]
    assert first == (await ws(type="data"))["revision"]

    await add_cellar(ws)
    changed = (await client.receive_json())["event"]["revision"]
    assert changed != first
    assert changed == (await ws(type="data"))["revision"]


async def test_labels_are_served_without_a_www_folder_at_start(
    hass: HomeAssistant, entry, labels_dir, hass_client_no_auth
) -> None:
    """Home Assistant serves /local/ only if www existed when it started."""
    (labels_dir / "label.jpg").write_bytes(b"\xff\xd8\xffphoto")
    client = await hass_client_no_auth()
    response = await client.get("/local/wine_labels/label.jpg")
    assert response.status == 200
    assert await response.read() == b"\xff\xd8\xffphoto"


async def test_service_reports_an_unloaded_entry(hass: HomeAssistant, entry) -> None:
    await hass.config_entries.async_unload(entry.entry_id)
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(DOMAIN, "rebuild_ready", blocking=True)


async def test_storage_file_of_an_older_version_loads(hass: HomeAssistant, dependencies, hass_storage) -> None:
    """Without a migration hook Home Assistant refuses the file and setup retries forever."""
    hass_storage[f"{DOMAIN}.data"] = {
        "version": 1, "minor_version": 1, "key": f"{DOMAIN}.data",
        "data": {
            "version": 1,
            "cellars": [{"id": "c", "name": "Old", "rows": 2, "bottles_per_row": 3}],
            "bottles": [{"id": "b", "cellar_id": "c", "row": 2, "position": 1, "wine_name": "W"}],
        },
    }
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={"title": "C"}, options={})
    entry.add_to_hass(hass)
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    data = await hass.data[DOMAIN][entry.entry_id]["store"].async_get_cached()
    assert [shelf["id"] for shelf in data["cellars"][0]["shelves"]] == ["c_shelf_1", "c_shelf_2"]
    assert data["bottles"][0]["shelf_id"] == "c_shelf_2"
