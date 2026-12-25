"""Bottles without a slot, the journal, the wish list, and changes to several bottles."""
from __future__ import annotations

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from .common import DOMAIN, add_cellar, add_photo, photo_exists, save_bottle


async def fails(hass_ws_client, hass, **msg) -> str:
    """Send a command that must be refused; return the reason."""
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({**msg, "type": f"{DOMAIN}/{msg['type']}"})
    reply = await client.receive_json()
    assert not reply["success"], reply
    return reply["error"]["message"]


async def test_new_details_are_stored_and_checked(hass: HomeAssistant, ws, hass_ws_client) -> None:
    cellar = await add_cellar(ws)
    bottle = await save_bottle(
        ws, cellar, 1, wine_name="A", size_ml=1500, purchased_at="2026-02-03", shop="Anna's",
        rating=4.6, aging_start_year=2020, peak_start_year=2022, peak_end_year=2024, aging_end_year=2030,
    )
    assert (bottle["size_ml"], bottle["purchased_at"], bottle["shop"], bottle["rating"]) == (
        1500, "2026-02-03", "Anna's", 4.6)
    assert bottle["place"] == ""
    # An ordinary bottle has no size, and a day that is none is dropped.
    bottle = await save_bottle(ws, cellar, 2, wine_name="B", size_ml=750, purchased_at="yesterday")
    assert (bottle["size_ml"], bottle["purchased_at"]) == (None, "")
    message = await fails(
        hass_ws_client, hass, type="save_bottle", cellar_id=cellar, shelf_id="s1", lane="front",
        position=3, wine_name="C", aging_start_year=2020, peak_start_year=2019,
    )
    assert "not in order" in message


@pytest.mark.parametrize(
    ("years", "stage"),
    [
        ((1, 5, None, None), "young"),
        ((-5, 5, None, None), "ready"),
        ((-5, 0, None, None), "soon"),
        ((-5, -1, None, None), "past"),
        ((None, 5, None, None), "none"),
        ((-5, 5, 1, 3), "ready"),
        ((-5, 5, -1, 3), "peak"),
        ((-5, 5, None, 3), "peak"),
        ((-5, 5, -3, -1), "soon"),
        ((-5, 0, -1, 0), "soon"),
    ],
)
async def test_drinking_stages(ws, years, stage) -> None:
    year = dt_util.now().year
    names = ("aging_start_year", "aging_end_year", "peak_start_year", "peak_end_year")
    cellar = await add_cellar(ws)
    bottle = await save_bottle(
        ws, cellar, 1, wine_name="A",
        **{name: None if value is None else year + value for name, value in zip(names, years, strict=True)},
    )
    assert bottle["drink_stage"] == stage


async def test_bottles_without_a_slot(hass: HomeAssistant, ws) -> None:
    cellar = await add_cellar(ws)
    await ws(type="save_bottle", wine_name="Case", quantity=3, place="ordered", place_note="Shop", expected_at="2027-01-05")
    data = await ws(type="data")
    assert data["bottles"] == []
    assert [(b["place"], b["place_note"], b["expected_at"], b["cellar_id"]) for b in data["loose_bottles"]] == [
        ("ordered", "Shop", "2027-01-05", "")] * 3
    first, second, third = (b["id"] for b in data["loose_bottles"])

    # Into a slot: what only a bottle elsewhere has is gone.
    await ws(type="move_bottle", bottle_id=first, cellar_id=cellar, shelf_id="s1", lane="front", position=4)
    data = await ws(type="data")
    assert [(b["id"], b["position"], b["place"], b["expected_at"]) for b in data["bottles"]] == [(first, 4, "", "")]
    # The others follow into the next free slots.
    assert await ws(type="move_bottles", bottle_ids=[first, second, third], cellar_id=cellar) == {"moved": 2}
    data = await ws(type="data")
    assert sorted((b["position"], b["id"]) for b in data["bottles"]) == sorted([(4, first), (1, second), (2, third)])
    assert data["loose_bottles"] == []
    # And out again, by editing one.
    await ws(type="save_bottle", bottle_id=first, wine_name="Case", place="storage", place_note="Garage")
    data = await ws(type="data")
    assert [(b["id"], b["place_note"]) for b in data["loose_bottles"]] == [(first, "Garage")]
    assert len(data["bottles"]) == 2


async def test_moving_too_many_moves_none(hass: HomeAssistant, ws, hass_ws_client) -> None:
    cellar = await add_cellar(ws)
    await ws(type="save_bottle", wine_name="Case", quantity=7)
    ids = [b["id"] for b in (await ws(type="data"))["loose_bottles"]]
    assert await fails(hass_ws_client, hass, type="move_bottles", bottle_ids=ids, cellar_id=cellar) == "Not enough free slots"
    assert await fails(hass_ws_client, hass, type="move_bottles", bottle_ids=["x"], cellar_id=cellar) == "Bottle not found"
    assert len((await ws(type="data"))["loose_bottles"]) == 7


async def test_several_bottles_change_at_once(hass: HomeAssistant, ws, hass_ws_client) -> None:
    cellar = await add_cellar(ws)
    a = await save_bottle(ws, cellar, 1, wine_name="A", aging_start_year=2030, aging_end_year=2035)
    await ws(type="save_bottle", wine_name="B")
    b = (await ws(type="data"))["loose_bottles"][0]
    assert await ws(type="update_bottles", bottle_ids=[a["id"], b["id"]], changes={"shop": "S", "price": 12.5}) == {"changed": 2}
    data = await ws(type="data")
    assert [(x["shop"], x["price"], x["wine_name"]) for x in (*data["bottles"], *data["loose_bottles"])] == [
        ("S", 12.5, "A"), ("S", 12.5, "B")]
    # Nothing at all when it does not fit one of them, or is not a detail.
    assert "not in order" in await fails(
        hass_ws_client, hass, type="update_bottles", bottle_ids=[b["id"], a["id"]], changes={"aging_end_year": 2020})
    assert "Cannot change cellar_id" in await fails(
        hass_ws_client, hass, type="update_bottles", bottle_ids=[a["id"]], changes={"cellar_id": ""})
    assert (await ws(type="data"))["loose_bottles"][0]["aging_end_year"] is None

    assert await ws(type="delete_bottles", bottle_ids=[a["id"], b["id"]]) == {"deleted": 2}
    data = await ws(type="data")
    assert data["bottles"] == data["loose_bottles"] == data["consumed_bottles"] == []


async def test_journal(hass: HomeAssistant, ws, hass_ws_client) -> None:
    cellar = await add_cellar(ws)
    a = await save_bottle(ws, cellar, 1, wine_name="A", rating=3)
    b = await save_bottle(ws, cellar, 2, wine_name="B", rating=3)
    entry = (await ws(
        type="consume_bottle", bottle_id=a["id"], rating=4.5, tasting_note=" Lovely ", occasion="Birthday",
        consumed_at="2026-01-02",
    ))["consumed_id"]
    (other,) = (await ws(type="consume_bottles", bottle_ids=[b["id"]], reason="gift"))["consumed_ids"]
    drunk = {x["id"]: x for x in (await ws(type="data"))["consumed_bottles"]}
    assert (drunk[entry]["consumed_reason"], drunk[entry]["rating"], drunk[entry]["tasting_note"]) == ("drank", 4.5, "Lovely")
    assert drunk[entry]["consumed_at"].startswith("2026-01-02")
    assert (drunk[other]["consumed_reason"], drunk[other]["rating"]) == ("gift", 3)

    await ws(type="update_consumed", consumed_id=entry, tasting_note="Even better", consumed_at="2026-01-05")
    before = drunk[other]["consumed_at"]
    await ws(type="update_consumed", consumed_id=other, consumed_reason="corked",
             consumed_at=dt_util.as_local(dt_util.parse_datetime(before)).date().isoformat())
    drunk = {x["id"]: x for x in (await ws(type="data"))["consumed_bottles"]}
    assert (drunk[entry]["tasting_note"], drunk[entry]["occasion"]) == ("Even better", "Birthday")
    assert drunk[entry]["consumed_at"].startswith("2026-01-05")
    # The same day keeps its time.
    assert (drunk[other]["consumed_reason"], drunk[other]["consumed_at"]) == ("corked", before)

    # Back in its slot, without what the journal said.
    assert (await ws(type="restore_consumed_bottle", consumed_id=entry))["bottle_id"] == a["id"]
    (back,) = (await ws(type="data"))["bottles"]
    assert (back["position"], back["tasting_note"], back["consumed_reason"], back["consumed_at"]) == (1, "", "", "")


async def test_journal_rating_left_out_or_emptied(hass: HomeAssistant, ws) -> None:
    cellar = await add_cellar(ws)
    ids = [(await save_bottle(ws, cellar, n, wine_name="A", rating=3))["id"] for n in (1, 2)]
    kept = (await ws(type="consume_bottle", bottle_id=ids[0]))["consumed_id"]
    emptied = (await ws(type="consume_bottle", bottle_id=ids[1], rating=None))["consumed_id"]
    ratings = {x["id"]: x["rating"] for x in (await ws(type="data"))["consumed_bottles"]}
    assert ratings == {kept: 3, emptied: None}
    # Back in its slot, a bottle has the rating it had.
    await ws(type="restore_consumed_bottle", consumed_id=emptied)
    assert [b["rating"] for b in (await ws(type="data"))["bottles"]] == [3]


@pytest.mark.parametrize(("typed", "saved"), [
    ("www.vivino.com/w/1", "https://www.vivino.com/w/1"),
    ("vivino.com?w=1", "https://vivino.com?w=1"),
    ("http://shop.example/a", "http://shop.example/a"),
    ("javascript:alert(1)", None),
    ("data:text/html,x.com", None),
    ("just a note", None),
])
async def test_web_addresses(hass: HomeAssistant, ws, typed: str, saved: str | None) -> None:
    await ws(type="save_wish", wine_name="A", saq_url=typed)
    assert (await ws(type="data"))["wishlist"][0]["saq_url"] == saved


async def test_journal_outlives_the_cellar(hass: HomeAssistant, ws, hass_ws_client, labels_dir) -> None:
    cellar = await add_cellar(ws)
    photo = add_photo(labels_dir, "a.jpg")
    a = await save_bottle(ws, cellar, 1, wine_name="A", image_path=photo)
    await save_bottle(ws, cellar, 2, wine_name="B")
    entry = (await ws(type="consume_bottle", bottle_id=a["id"]))["consumed_id"]
    await ws(type="delete_cellar", cellar_id=cellar)
    data = await ws(type="data")
    assert data["bottles"] == []
    (kept,) = data["consumed_bottles"]
    assert (kept["wine_name"], kept["cellar_name"]) == ("A", "C")
    assert photo_exists(labels_dir, kept["image_path"])
    # Its shelf is gone: it can only go back without a slot.
    assert await fails(hass_ws_client, hass, type="restore_consumed_bottle", consumed_id=entry) == "Shelf not found"
    await ws(type="restore_consumed_bottle", consumed_id=entry, without_slot=True)
    data = await ws(type="data")
    assert [(b["id"], b["place"]) for b in data["loose_bottles"]] == [(a["id"], "storage")]


async def test_wish_list(hass: HomeAssistant, ws, hass_ws_client) -> None:
    wish = (await ws(type="save_wish", wine_name="Barolo", producer="Vietti", vintage=2019, quantity=2, notes="For Dad"))["wish_id"]
    await ws(type="save_wish", wish_id=wish, done=True)
    (stored,) = (await ws(type="data"))["wishlist"]
    assert (stored["producer"], stored["quantity"], stored["done"]) == ("Vietti", 2, True)
    assert await fails(hass_ws_client, hass, type="save_wish", wine_name=" ") == "Wine name is required"
    assert "no longer" in await fails(hass_ws_client, hass, type="save_wish", wish_id="x", done=True)
    await ws(type="delete_wish", wish_ids=[wish])
    assert (await ws(type="data"))["wishlist"] == []


async def test_photo_of_a_wish_is_kept(hass: HomeAssistant, ws, labels_dir) -> None:
    """The daily sweep and a deleted bottle leave a photo that a wish uses."""
    cellar = await add_cellar(ws)
    bottle = await save_bottle(ws, cellar, 1, wine_name="A", image_path=add_photo(labels_dir, "a.jpg"))
    await ws(type="save_wish", wine_name="A", image_path=bottle["image_path"])
    await ws(type="delete_bottle", bottle_id=bottle["id"])
    assert photo_exists(labels_dir, bottle["image_path"])


async def test_details_reach_loose_bottles_of_the_wine(ws) -> None:
    cellar = await add_cellar(ws)
    await ws(type="save_bottle", wine_name="A")
    loose = (await ws(type="data"))["loose_bottles"][0]["id"]
    await save_bottle(
        ws, cellar, 1, wine_name="A", region="R", aging_start_year=2020, aging_end_year=2030, peak_start_year=2024,
        same_wine={"bottle_ids": [loose], "fill": ["region", "window"], "replace": []},
    )
    (bottle,) = (await ws(type="data"))["loose_bottles"]
    assert (bottle["region"], bottle["aging_end_year"], bottle["peak_start_year"]) == ("R", 2030, 2024)


async def test_climate_settings(hass: HomeAssistant, ws, hass_ws_client) -> None:
    shelves = [{"id": "s1", "capacity_front": 6}]
    climate = {"temperature_entity": "sensor.fridge", "humidity_entity": "light.x", "temperature_max": 15}
    await ws(type="save_cellar", name="C", shelves=shelves, climate=climate)
    (cellar,) = (await ws(type="data"))["cellars"]
    assert (cellar["temperature_entity"], cellar["humidity_entity"], cellar["temperature_max"], cellar["temperature_min"]) == (
        "sensor.fridge", "", 15, None)
    # A card from before this version does not send them: they stay.
    await ws(type="save_cellar", cellar_id=cellar["id"], name="C2", shelves=shelves)
    (cellar,) = (await ws(type="data"))["cellars"]
    assert (cellar["name"], cellar["temperature_entity"]) == ("C2", "sensor.fridge")
    assert "below" in await fails(
        hass_ws_client, hass, type="save_cellar", name="D", shelves=shelves,
        climate={"temperature_min": 15, "temperature_max": 10})


async def test_data_from_before_loads(hass: HomeAssistant, dependencies, hass_storage) -> None:
    """A file of version 2.5 has none of the new lists and fields."""
    from unittest.mock import patch

    from .common import MockConfigEntry

    bottle = {"id": "b", "cellar_id": "c", "shelf_id": "s1", "lane": "front", "position": 1, "wine_name": "A", "rating": 4}
    hass_storage[f"{DOMAIN}.data"] = {"version": 2, "minor_version": 1, "key": f"{DOMAIN}.data", "data": {
        "version": 2, "cellars": [{"id": "c", "name": "C", "shelves": [{"id": "s1", "capacity_front": 3}]}],
        "bottles": [bottle], "consumed_bottles": [{**bottle, "id": "d", "consumed_at": "2025-05-01T18:00:00+00:00"}]}}
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={"title": "C"}, options={}, minor_version=2)
    entry.add_to_hass(hass)
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    data = await hass.data[DOMAIN]["store"].async_get_cached()
    assert (data["bottles"][0]["rating"], data["bottles"][0]["size_ml"]) == (4, None)
    assert (data["consumed_bottles"][0]["consumed_reason"], data["loose_bottles"], data["wishlist"]) == ("", [], [])


async def test_an_older_card_keeps_what_it_does_not_know(ws) -> None:
    """A tablet that still shows the card of version 2.5 saves without the newer fields."""
    cellar = await add_cellar(ws)
    window = {"aging_start_year": 2020, "aging_end_year": 2030}
    newer = {"size_ml": 1500, "purchased_at": "2026-02-03", "shop": "Anna's", "peak_start_year": 2022, "peak_end_year": 2024}
    bottle = await save_bottle(ws, cellar, 1, wine_name="A", **window, **newer)
    edited = await save_bottle(ws, cellar, 1, bottle_id=bottle["id"], wine_name="A", notes="n", **window)
    assert {key: edited[key] for key in newer} == newer and edited["notes"] == "n"
    # Best years outside the window it now has are dropped, not a reason to refuse.
    edited = await save_bottle(ws, cellar, 1, bottle_id=bottle["id"], wine_name="A", aging_start_year=2023, aging_end_year=2030)
    assert (edited["peak_start_year"], edited["peak_end_year"], edited["size_ml"]) == (None, None, 1500)
    # Sent empty, they are cleared.
    edited = await save_bottle(ws, cellar, 1, bottle_id=bottle["id"], wine_name="A", size_ml=None, purchased_at="", shop="")
    assert (edited["size_ml"], edited["purchased_at"], edited["shop"]) == (None, "", "")


@pytest.mark.parametrize("before", [4.5, None])
async def test_undo_gives_the_rating_back(ws, before) -> None:
    cellar = await add_cellar(ws)
    bottle = await save_bottle(ws, cellar, 1, wine_name="A", rating=before)
    entry_id = (await ws(type="consume_bottle", bottle_id=bottle["id"], rating=1))["consumed_id"]
    assert (await ws(type="data"))["consumed_bottles"][0]["rating"] == 1
    await ws(type="restore_consumed_bottle", consumed_id=entry_id)
    assert (await ws(type="data"))["bottles"][0]["rating"] == before


async def test_reading_the_same_file_twice_adds_it_once(ws) -> None:
    text = "list,wine_name,id\nin_cellar,A,abc123\ndrunk,B,def456\nwishlist,C,<b>\n"
    first = await ws(type="import", text=text)
    assert (first["loose_bottles"], first["consumed_bottles"], first["wishlist"]) == (1, 1, 1)
    second = await ws(type="import", text=text)
    # An id that none of ours looks like is not taken over.
    assert (second["loose_bottles"], second["consumed_bottles"], second["wishlist"]) == (0, 0, 1)
    assert "<b>" not in [wish["id"] for wish in (await ws(type="data"))["wishlist"]]
