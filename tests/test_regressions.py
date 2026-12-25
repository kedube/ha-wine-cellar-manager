"""Bugs found in a review of the whole integration, each with a test that failed before its fix."""
from __future__ import annotations

import asyncio
import json
import threading
import time
from datetime import date

import pytest
from yarl import URL

from custom_components.wine_cellar_manager import (
    gemini_vision,
    picture_search,
    transfer,
)
from custom_components.wine_cellar_manager.climate_watch import problems
from custom_components.wine_cellar_manager.storage import async_get_store

from .common import DOMAIN, add_cellar, add_photo, photo_exists, save_bottle
from .test_gemini import fake_genai, gemini_entry  # noqa: F401


async def _send(client, command: str, **msg) -> dict:
    await client.send_json_auto_id({**msg, "type": f"{DOMAIN}/{command}"})
    return await client.receive_json()


async def test_a_runaway_ai_answer_does_not_freeze_home_assistant(
    hass, gemini_entry, labels_dir, fake_genai, ws  # noqa: F811
) -> None:
    fake_genai["answer"] = json.dumps({"wine_name": "Barolo" + " " * 1500 + "Riserva"})
    longest = 0.0

    async def heartbeat() -> None:
        nonlocal longest
        while True:
            before = time.perf_counter()
            await asyncio.sleep(0.01)
            longest = max(longest, time.perf_counter() - before)

    beat = asyncio.create_task(heartbeat())
    result = await ws(type="unified_analyze", image_path=add_photo(labels_dir, "label.jpg"))
    beat.cancel()
    assert longest < 0.5, f"Home Assistant stood still for {longest:.1f} s"
    assert result["suggestion"]["wine_name"] == "Barolo Riserva"


async def test_an_import_during_a_reload_is_not_lost(hass, entry, ws, monkeypatch) -> None:
    """Someone saves the options while a file is being read."""
    reading, go_on = threading.Event(), threading.Event()
    read_wines = transfer.read_wines

    def slow(*args):
        reading.set()
        go_on.wait(5)
        return read_wines(*args)

    monkeypatch.setattr(transfer, "read_wines", slow)
    importing = asyncio.create_task(ws(type="import", text="wine,qty\nBarolo,3\n"))
    await hass.async_add_executor_job(reading.wait, 5)
    await hass.config_entries.async_reload(entry.entry_id)
    go_on.set()
    assert (await importing)["loose_bottles"] == 3  # the card says: 3 bottles added
    data = await async_get_store(hass).async_get_cached()
    assert len(data["loose_bottles"]) == 3


async def test_a_change_from_before_a_reload_is_not_overwritten_on_disk(hass, entry, ws, hass_storage) -> None:
    store = async_get_store(hass)  # what a command that began before the reload holds
    await hass.config_entries.async_reload(entry.entry_id)
    await store.async_add_bottles([{"wine_name": "Barolo"}])
    await ws(type="save_bottle", wine_name="Chablis", place="storage")
    saved = hass_storage["wine_cellar_manager.data"]["data"]["loose_bottles"]
    assert {bottle["wine_name"] for bottle in saved} == {"Barolo", "Chablis"}


def test_the_import_limit_holds_for_wishes_too() -> None:
    text = "list,wine_name,quantity\n" + "wishlist,A,240\n" * 50  # 12,000 bottles
    wines = transfer.read_wines(text, date(2026, 12, 25)).wines
    with pytest.raises(ValueError, match="more than"):
        transfer.as_list(wines, "bottles")


async def test_the_api_key_stays_out_of_messages_and_the_log(
    hass, gemini_entry, labels_dir, hass_ws_client, caplog, monkeypatch, fake_genai  # noqa: F811
) -> None:
    hass.config_entries.async_update_entry(
        gemini_entry, options={**gemini_entry.options, "gemini_api_key": "AIzaSECRET"}
    )
    await hass.async_block_till_done()

    def refuse(*_args):
        raise RuntimeError("403 PERMISSION_DENIED. Consumer 'api_key:AIzaSECRET' has been suspended.")

    monkeypatch.setattr(gemini_vision, "_generate", refuse)
    answer = await _send(
        await hass_ws_client(hass), "unified_analyze", image_path=add_photo(labels_dir, "l.jpg")
    )
    assert "has been suspended" in answer["error"]["message"]
    assert "AIzaSECRET" not in answer["error"]["message"]
    assert "AIzaSECRET" not in caplog.text


@pytest.mark.parametrize("address", ["https://127.1/", "https://2130706433/", "https://192.168.257/"])
def test_short_forms_of_home_addresses_are_refused(address) -> None:
    assert picture_search._is_allowed(URL(address)) is False


# The card never sends these four, but another client can.


async def test_a_refused_save_keeps_the_photo(hass, ws, labels_dir, hass_ws_client) -> None:
    bottle = {
        "cellar_id": await add_cellar(ws), "shelf_id": "s1", "wine_name": "Barolo",
        "image_path": add_photo(labels_dir, "label_1700000000_0123abcd.jpg"),
    }
    client = await hass_ws_client(hass)
    assert not (await _send(client, "save_bottle", **bottle, aging_start_year=2040, aging_end_year=2030))["success"]
    await ws(type="save_bottle", **bottle, aging_start_year=2030, aging_end_year=2040)
    assert photo_exists(labels_dir, (await ws(type="data"))["bottles"][0]["image_path"])


async def test_one_limit_cannot_make_every_temperature_wrong(hass, ws, hass_ws_client) -> None:
    climate = {"temperature_entity": "sensor.t", "temperature_min": 19}  # the usual maximum is 18
    answer = await _send(await hass_ws_client(hass), "save_cellar", name="K", shelves=[{"id": "s1"}], climate=climate)
    if answer["success"]:
        cellar = (await ws(type="data"))["cellars"][0]
        found = []
        for degrees in range(40):
            hass.states.async_set("sensor.t", str(degrees), {"unit_of_measurement": "°C"})
            found.append(problems(hass, cellar))
        assert [] in found


async def test_a_price_that_is_no_number_does_not_stop_the_sensor(hass, ws) -> None:
    cellar = await add_cellar(ws)
    bottle = await save_bottle(ws, cellar, 1, wine_name="A", price=10)
    await ws(type="update_bottles", bottle_ids=[bottle["id"]], changes={"price": "nan"})
    await save_bottle(ws, cellar, 2, wine_name="B", price=7)
    await hass.async_block_till_done()
    assert float(hass.states.get("sensor.cellar_total_value").state) == 7


async def test_a_day_at_the_edge_of_the_calendar_does_not_stop_the_export(hass, ws) -> None:
    await hass.config.async_set_time_zone("America/New_York")
    await ws(type="save_bottle", wine_name="A", place="storage")
    bottle = (await ws(type="data"))["loose_bottles"][0]
    await ws(type="consume_bottle", bottle_id=bottle["id"], consumed_at="0001-01-01T00:00:00+00:00")
    assert "A" in transfer.export_csv(await async_get_store(hass).async_get_cached(), "EUR")


async def test_a_loaded_copy_is_private(hass, ws) -> None:
    await save_bottle(ws, await add_cellar(ws), 1, wine_name="A")
    await ws(type="save_wish", wine_name="W")
    store = async_get_store(hass)
    before = json.dumps(await store.async_get_cached())
    copy = await store.async_load()
    copy["cellars"][0]["shelves"][0]["name"] = "x"
    copy["bottles"][0]["wine_name"] = copy["wishlist"][0]["wine_name"] = "x"
    copy["loose_bottles"].append({})
    assert json.dumps(await store.async_get_cached()) == before
