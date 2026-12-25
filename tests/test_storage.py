"""Bottle data and shared label images, through the websocket commands."""
from __future__ import annotations

import asyncio
import os
import time
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant, callback

from .common import DOMAIN, LABELS, add_cellar, add_photo, photo_exists, save_bottle


async def _raw(client, **msg) -> dict:
    """Send a command without asserting success; return the whole reply."""
    msg["type"] = f"{DOMAIN}/{msg['type']}"
    await client.send_json_auto_id(msg)
    return await client.receive_json()


def _age(path: Path, days: float) -> None:
    """Make a file look `days` old."""
    stamp = time.time() - days * 86400
    os.utime(path, (stamp, stamp))


async def test_editing_other_fields_keeps_image_file(hass: HomeAssistant, ws, labels_dir: Path) -> None:
    cellar = await add_cellar(ws)
    bottle = await save_bottle(ws, cellar, 1, wine_name="Margaux", producer="Ch", image_path=add_photo(labels_dir, "up.jpg"))
    path = bottle["image_path"]
    await save_bottle(ws, cellar, 1, bottle_id=bottle["id"], wine_name="Margaux", producer="Ch", image_path=path, notes="lovely")
    data = await ws(type="data")
    assert data["bottles"][0]["image_path"] == path, "an unchanged image must not be renamed on every edit"
    assert photo_exists(labels_dir, path)


async def test_renaming_into_a_twin_keeps_own_photo(hass: HomeAssistant, ws, labels_dir: Path) -> None:
    cellar = await add_cellar(ws)
    await save_bottle(ws, cellar, 1, wine_name="Margaux", producer="Ch", image_path=add_photo(labels_dir, "y.jpg"))
    x = await save_bottle(ws, cellar, 2, wine_name="Other", producer="Ch", image_path=add_photo(labels_dir, "x.jpg"))
    await save_bottle(ws, cellar, 2, bottle_id=x["id"], wine_name="Margaux", producer="Ch", image_path=x["image_path"])
    data = await ws(type="data")
    renamed = next(b for b in data["bottles"] if b["id"] == x["id"])
    assert renamed["image_path"] == x["image_path"]
    assert photo_exists(labels_dir, x["image_path"])


async def test_replacing_photo_of_a_shared_wine(hass: HomeAssistant, ws, labels_dir: Path) -> None:
    cellar = await add_cellar(ws)
    y = await save_bottle(ws, cellar, 1, wine_name="Margaux", producer="Ch", image_path=add_photo(labels_dir, "old.jpg"))
    z = await save_bottle(ws, cellar, 2, wine_name="Margaux", producer="Ch", image_path=y["image_path"])
    assert z["image_path"] == y["image_path"]
    new = add_photo(labels_dir, "better.jpg")
    await save_bottle(ws, cellar, 2, bottle_id=z["id"], wine_name="Margaux", producer="Ch", image_path=new)
    data = await ws(type="data")
    replaced = next(b for b in data["bottles"] if b["id"] == z["id"])
    assert replaced["image_path"] != y["image_path"], "a deliberately replaced photo must not revert to the twin's"
    assert photo_exists(labels_dir, replaced["image_path"])
    assert photo_exists(labels_dir, y["image_path"])


async def test_new_twin_shares_existing_image(hass: HomeAssistant, ws, labels_dir: Path) -> None:
    cellar = await add_cellar(ws)
    y = await save_bottle(ws, cellar, 1, wine_name="Margaux", producer="Ch", image_path=add_photo(labels_dir, "a.jpg"))
    duplicate = add_photo(labels_dir, "b.jpg")
    w = await save_bottle(ws, cellar, 2, wine_name="Margaux", producer="Ch", image_path=duplicate)
    assert w["image_path"] == y["image_path"]
    assert not photo_exists(labels_dir, duplicate)


async def test_cropping_a_shared_photo_reaches_every_bottle_using_it(hass: HomeAssistant, ws, labels_dir: Path) -> None:
    cellar = await add_cellar(ws)
    wine = {"wine_name": "Margaux", "vintage": 2015}
    first = await save_bottle(ws, cellar, 1, **wine, image_path=add_photo(labels_dir, "a.jpg"))
    second = await save_bottle(ws, cellar, 2, **wine, image_path=first["image_path"])
    other = await save_bottle(ws, cellar, 3, wine_name="Barolo", image_path=add_photo(labels_dir, "b.jpg"))
    assert not first["label_checked"]

    first = await save_bottle(
        ws, cellar, 1, **wine, bottle_id=first["id"], image_path=add_photo(labels_dir, "crop.jpg"),
        label_checked=True, same_photo=True,
    )
    bottles = {b["position"]: b for b in (await ws(type="data"))["bottles"]}
    assert bottles[2]["image_path"] == first["image_path"] != second["image_path"]
    assert [bottles[n]["label_checked"] for n in (1, 2, 3)] == [True, True, False]
    # An edit sheet still open on the second bottle would bring the old photo back.
    assert bottles[2]["updated_at"] != second["updated_at"]
    assert bottles[3] == other
    assert not photo_exists(labels_dir, second["image_path"])

    # Kept by an edit that leaves the photo alone, not by one that replaces it.
    first = await save_bottle(ws, cellar, 1, **wine, bottle_id=first["id"], image_path=first["image_path"], notes="x")
    assert first["label_checked"]
    first = await save_bottle(ws, cellar, 1, **wine, bottle_id=first["id"], image_path=add_photo(labels_dir, "c.jpg"))
    assert not first["label_checked"]
    assert photo_exists(labels_dir, bottles[2]["image_path"])


async def test_details_reach_the_other_bottles_of_the_wine(hass: HomeAssistant, ws, labels_dir: Path, hass_ws_client) -> None:
    cellar = await add_cellar(ws)
    wine = {"wine_name": "Barolo", "vintage": 2017}
    await save_bottle(ws, cellar, 1, **wine, wine_type="unset")
    mine = {"price": 30, "notes": "From Anna", "region": "Langhe", "rating": 4, "image_path": add_photo(labels_dir, "own.jpg")}
    await save_bottle(ws, cellar, 2, **wine, wine_type="unset", **mine)
    await save_bottle(ws, cellar, 3, wine_name="Barolo", wine_type="unset")
    await save_bottle(ws, cellar, 4, wine_name="Chianti")

    async def bottles() -> dict[int, dict]:
        return {b["position"]: b for b in (await ws(type="data"))["bottles"]}

    before = await bottles()
    found = {
        "producer": "Fontanafredda", "region": "Piedmont", "country": "", "varietal": "Nebbiolo", "wine_type": "red", "price": 42,
        "aging_start_year": 2024, "aging_end_year": 2032, "notes": "Rose, tar", "rating": 5, "alcohol_pct": 14,
        "image_path": add_photo(labels_dir, "new.jpg"), "label_checked": True,
    }
    everything = ["producer", "region", "country", "varietal", "wine_type", "price", "window", "notes", "alcohol_pct", "image_path"]
    same = {"bottle_ids": [before[n]["id"] for n in (1, 2, 3)] + ["gone"], "fill": everything}
    first = await save_bottle(ws, cellar, 1, bottle_id=before[1]["id"], **wine, **found, same_wine=same)
    after = await bottles()
    second, third = after[2], after[3]
    # Only what was missing; nothing of its own is lost, and a rating is personal.
    assert {key: second[key] for key in ("price", "notes", "region", "rating")} == {key: mine[key] for key in ("price", "notes", "region", "rating")}
    assert (second["producer"], second["varietal"], second["wine_type"], second["alcohol_pct"]) == ("Fontanafredda", "Nebbiolo", "red", 14)
    assert (second["aging_start_year"], second["aging_end_year"]) == (2024, 2032)
    assert second["image_path"] == before[2]["image_path"]
    assert second["updated_at"] != before[2]["updated_at"]
    # A drinking window belongs to a vintage, which this one does not have.
    assert (third["region"], third["price"], third["rating"], third["aging_start_year"]) == ("Piedmont", 42, None, None)
    assert third["image_path"] == first["image_path"]
    assert third["label_checked"]
    assert after[4] == before[4]

    # Chosen details replace what is there, but never with nothing.
    same = {"bottle_ids": [second["id"], third["id"]], "fill": ["window"], "replace": ["vintage", "region", "price", "country"]}
    await save_bottle(ws, cellar, 1, bottle_id=first["id"], **wine, **found | {"image_path": first["image_path"]}, same_wine=same)
    after = await bottles()
    assert [(b["vintage"], b["region"], b["price"], b["aging_end_year"]) for b in (after[2], after[3])] == [(2017, "Piedmont", 42, 2032)] * 2
    assert after[2]["notes"] == "From Anna"

    # A new bottle can complete the ones already there too.
    chianti = {"bottle_ids": [after[4]["id"]], "fill": ["country"]}
    await save_bottle(ws, cellar, 5, wine_name="Chianti", country="Italy", same_wine=chianti)
    assert (await bottles())[4]["country"] == "Italy"

    client = await hass_ws_client(hass)
    for bad in ({"fill": ["rating"]}, {"replace": ["image_path"]}, {"replace": ["id"]}):
        reply = await _raw(
            client, type="save_bottle", cellar_id=cellar, shelf_id="s1", lane="front", position=6,
            wine_name="x", same_wine={"bottle_ids": [], **bad},
        )
        assert reply["error"]["code"] == "invalid_format", bad


async def test_older_photos_are_replaced_and_put_back(hass: HomeAssistant, ws, labels_dir: Path, hass_ws_client) -> None:
    cellar = await add_cellar(ws)
    old, new = add_photo(labels_dir, "a_1700000000_0000000a.jpg"), add_photo(labels_dir, "a_1700000001_0000000b.jpg")
    fine = add_photo(labels_dir, "b_1700000000_0000000c.jpg")
    for position, name in enumerate(("Margaux", "Margaux 2", "Barolo"), 1):
        await save_bottle(ws, cellar, position, wine_name=name)
    store = hass.data[DOMAIN]["store"]
    data = await store.async_load()
    for bottle, image in zip(data["bottles"], (old, old, fine), strict=True):
        bottle["image_path"] = image
    await store.async_save(data)
    drunk = next(b for b in data["bottles"] if b["position"] == 2)
    await ws(type="consume_bottle", bottle_id=drunk["id"])
    os.utime(labels_dir / old[len(LABELS):], (1, 1))

    async def images() -> list[tuple[str, bool]]:
        data = await ws(type="data")
        return [(b["image_path"], b["label_checked"]) for b in data["bottles"] + data["consumed_bottles"]]

    assert await ws(type="replace_label_images", photos={old: new, fine: "", "/local/wine_labels/gone.jpg": ""}) == {"replaced": 1}
    assert await images() == [(new, True), (fine, True), (new, True)]
    # The original survives the sweep of unused photos for a day, for Undo.
    assert await store.async_remove_orphan_images() == 0
    assert await ws(type="replace_label_images", photos={new: old}) == {"replaced": 1}
    assert await images() == [(old, True), (fine, True), (old, True)]

    client = await hass_ws_client(hass)
    for bad in ("/local/wine_labels/none.jpg", "/local/wine_labels/../secrets.yaml", "https://example.com/a.jpg"):
        assert not (await _raw(client, type="replace_label_images", photos={old: bad}))["success"], bad
    assert (await images())[0] == (old, True)


async def test_deleting_a_bottle_keeps_a_shared_image(hass: HomeAssistant, ws, labels_dir: Path) -> None:
    cellar = await add_cellar(ws)
    y = await save_bottle(ws, cellar, 1, wine_name="Margaux", producer="Ch", image_path=add_photo(labels_dir, "a.jpg"))
    z = await save_bottle(ws, cellar, 2, wine_name="Margaux", producer="Ch", image_path=y["image_path"])
    await ws(type="delete_bottle", bottle_id=z["id"])
    assert photo_exists(labels_dir, y["image_path"])
    await ws(type="delete_bottle", bottle_id=y["id"])
    assert not photo_exists(labels_dir, y["image_path"])


async def test_get_data_with_huge_aging_window_is_fast(hass: HomeAssistant, ws) -> None:
    cellar = await add_cellar(ws)
    await save_bottle(ws, cellar, 1, wine_name="Forever", aging_start_year=1, aging_end_year=30_000_000)
    start = time.monotonic()
    data = await ws(type="data")
    assert time.monotonic() - start < 1.0
    assert set(data) == {"cellars", "bottles", "consumed_bottles", "revision", "ai_configured", "can_write", "picture_search",
        "loose_bottles", "wishlist", "taste"}


async def test_saving_a_consumed_bottle_does_not_bring_it_back(
    hass: HomeAssistant, ws, hass_ws_client
) -> None:
    """A second tab still shows the bottle and saves an edit after it was drunk."""
    cellar = await add_cellar(ws)
    bottle = await save_bottle(ws, cellar, 1, wine_name="Margaux")
    await ws(type="consume_bottle", bottle_id=bottle["id"])

    client = await hass_ws_client(hass)
    reply = await _raw(
        client, type="save_bottle", bottle_id=bottle["id"], cellar_id=cellar,
        shelf_id="s1", lane="front", position=1, wine_name="Margaux", notes="edited",
    )

    assert not reply["success"]
    assert reply["error"]["message"] == "Bottle not found", "the card translates this one"
    data = await ws(type="data")
    assert data["bottles"] == []
    assert len(data["consumed_bottles"]) == 1


@pytest.mark.parametrize(
    "shelves",
    [
        [{"id": "s1", "capacity_front": 10**9}],
        [{"id": "s1", "capacity_front": 6, "capacity_back": 201}],
        [{"id": "s1", "capacity_front": 6}, {"id": "s1", "capacity_front": 2}],
        ["s1"],
    ],
    ids=["huge-front", "huge-back", "duplicate-shelf-id", "not-an-object"],
)
async def test_save_cellar_rejects_unusable_shelves(
    hass: HomeAssistant, ws, hass_ws_client, shelves
) -> None:
    client = await hass_ws_client(hass)
    reply = await _raw(client, type="save_cellar", name="C", shelves=shelves)
    assert not reply["success"], f"stored {shelves!r}"
    assert (await ws(type="data"))["cellars"] == []


async def test_first_load_does_not_overwrite_a_concurrent_change(
    hass: HomeAssistant, labels_dir: Path
) -> None:
    """Two callers race the first load of a fresh store (as after a reload)."""
    from custom_components.wine_cellar_manager.storage import WineCellarStore

    seed = WineCellarStore(hass)
    await seed.async_save_cellar(None, "C", [{"id": "s1", "capacity_front": 6}])
    cellar = (await seed.async_get_cached())["cellars"][0]["id"]
    bottle_id = await seed.async_save_bottle(
        bottle_id=None, cellar_id=cellar, shelf_id="s1", lane="front",
        position=1, wine_name="X",
    )

    store = WineCellarStore(hass)
    real_load = store._store._async_load

    async def disk_read():  # a real load yields while the executor reads the file
        await asyncio.sleep(0)
        return await real_load()

    store._store._async_load = disk_read
    await asyncio.gather(store.async_consume_bottle(bottle_id), store.async_get_cached())

    cached = await store.async_get_cached()
    assert cached["bottles"] == [], "the stale first load replaced the consume in the cache"
    assert len(cached["consumed_bottles"]) == 1


async def test_delete_cellar_scans_bottles_once_and_keeps_shared_images(
    hass: HomeAssistant, ws, entry, labels_dir: Path
) -> None:
    store = hass.data[DOMAIN][entry.entry_id]["store"]
    gone = await add_cellar(ws)
    photos = []
    for pos in range(1, 7):
        bottle = await save_bottle(ws, gone, pos, wine_name=f"W{pos}",
                                   image_path=add_photo(labels_dir, f"p{pos}.jpg"))
        photos.append(bottle["image_path"])
    # A bottle in another cellar uses the first photo.
    await ws(type="save_cellar", name="Other", shelves=[{"id": "o1", "capacity_front": 2}])
    other = next(c["id"] for c in (await ws(type="data"))["cellars"] if c["name"] == "Other")
    await ws(type="save_bottle", cellar_id=other, shelf_id="o1", lane="front", position=1,
             wine_name="W1", image_path=photos[0])

    with patch.object(store, "_iter_all_bottles", wraps=store._iter_all_bottles) as scan:
        await ws(type="delete_cellar", cellar_id=gone)

    assert scan.call_count <= 2, f"{scan.call_count} full scans for 6 images"
    assert photo_exists(labels_dir, photos[0]), "another cellar still uses this photo"
    assert not any(photo_exists(labels_dir, photo) for photo in photos[1:])


async def test_editing_a_bottle_keeps_its_wine_year(hass: HomeAssistant, ws, entry) -> None:
    """wine_year is not in the card's save command; an edit must not wipe it."""
    store = hass.data[DOMAIN][entry.entry_id]["store"]
    cellar = await add_cellar(ws)
    bottle_id = await store.async_save_bottle(
        bottle_id=None, cellar_id=cellar, shelf_id="s1", lane="front",
        position=1, wine_name="Margaux", wine_year=2015,
    )
    await save_bottle(ws, cellar, 1, bottle_id=bottle_id, wine_name="Margaux", notes="lovely")
    stored = (await ws(type="data"))["bottles"][0]
    assert stored["notes"] == "lovely"
    assert stored["wine_year"] == 2015


async def test_unused_uploads_are_swept_after_a_day(
    hass: HomeAssistant, ws, entry, labels_dir: Path
) -> None:
    store = hass.data[DOMAIN][entry.entry_id]["store"]
    cellar = await add_cellar(ws)
    in_cellar = await save_bottle(ws, cellar, 1, wine_name="Kept",
                                  image_path=add_photo(labels_dir, "a_1700000000_00000001.jpg"))
    drunk = await save_bottle(ws, cellar, 2, wine_name="Drunk",
                              image_path=add_photo(labels_dir, "b_1700000000_00000002.jpg"))
    await ws(type="consume_bottle", bottle_id=drunk["id"])
    abandoned = add_photo(labels_dir, "c_1700000000_00000003.jpg")
    fresh = add_photo(labels_dir, "d_1700000000_00000004.jpg")
    not_ours = add_photo(labels_dir, "my_own_picture.jpg")
    for url in (in_cellar["image_path"], drunk["image_path"], abandoned, not_ours):
        _age(labels_dir / url[len(LABELS):], days=2)

    assert await store.async_remove_orphan_images() == 1

    assert not photo_exists(labels_dir, abandoned)
    for kept in (in_cellar["image_path"], drunk["image_path"], fresh, not_ours):
        assert photo_exists(labels_dir, kept), kept


async def test_failed_write_does_not_reveal_the_path(
    hass: HomeAssistant, ws, hass_ws_client, caplog
) -> None:
    client = await hass_ws_client(hass)
    disk_full = OSError(28, "No space left on device", "/srv/ha/www/wine_labels")
    with patch("os.makedirs", side_effect=disk_full):
        reply = await _raw(client, type="upload_label_image", filename="label.jpg",
                           data_base64="/9j/4AAQ")
    assert reply["error"]["message"] == "Could not save the image"
    assert "/srv/ha" in caplog.text, "the details still go to the log"


async def test_rebuild_ready_waits_for_a_change_in_progress(hass: HomeAssistant, entry) -> None:
    from homeassistant.helpers.dispatcher import async_dispatcher_connect

    store = hass.data[DOMAIN][entry.entry_id]["store"]
    saves = []

    # A @callback listener runs inline when the store sends the signal. A plain
    # callable (saves.append) would run in the executor and could land after
    # the asserts below.
    @callback
    def _on_save(payload) -> None:
        saves.append(payload)

    async_dispatcher_connect(hass, f"{DOMAIN}_data_changed", _on_save)
    async with store._lock:
        call = hass.async_create_task(
            hass.services.async_call(DOMAIN, "rebuild_ready", blocking=True)
        )
        for _ in range(5):
            await asyncio.sleep(0)
        assert not saves, "the service saved in the middle of another change"
    await call
    assert saves


async def _error(client, **msg) -> str:
    reply = await _raw(client, **msg)
    assert not reply["success"], msg
    return reply["error"]["message"]


async def test_edit_from_a_stale_copy_does_not_undo_a_move(
    hass: HomeAssistant, ws, hass_ws_client
) -> None:
    """Phone and tablet: the tablet moves the bottle, the phone then edits its old copy."""
    cellar = await add_cellar(ws)
    bottle = await save_bottle(ws, cellar, 1, wine_name="Margaux")
    await ws(type="move_bottle", bottle_id=bottle["id"], cellar_id=cellar, shelf_id="s1", lane="front", position=4)

    client = await hass_ws_client(hass)
    message = await _error(
        client, type="save_bottle", bottle_id=bottle["id"], cellar_id=cellar, shelf_id="s1",
        lane="front", position=1, wine_name="Margaux", rating=5, expected_updated_at=bottle["updated_at"],
    )
    assert message == "This bottle was changed elsewhere"
    stored = (await ws(type="data"))["bottles"][0]
    assert stored["position"] == 4 and stored["rating"] is None

    result = await ws(
        type="save_bottle", bottle_id=bottle["id"], cellar_id=cellar, shelf_id="s1", lane="front",
        position=4, wine_name="Margaux", rating=5, expected_updated_at=stored["updated_at"],
    )
    assert result == {"status": "success", "bottle_id": bottle["id"]}


async def test_edit_from_a_stale_cellar_copy_is_refused(hass: HomeAssistant, ws, hass_ws_client) -> None:
    cellar = await add_cellar(ws)
    loaded = (await ws(type="data"))["cellars"][0]
    await ws(type="save_cellar", cellar_id=cellar, name="Renamed elsewhere", shelves=loaded["shelves"],
             expected_updated_at=loaded["updated_at"])
    client = await hass_ws_client(hass)
    message = await _error(client, type="save_cellar", cellar_id=cellar, name="C",
                           shelves=loaded["shelves"], bg_color="#7b2130", expected_updated_at=loaded["updated_at"])
    assert message == "This cellar was changed elsewhere"
    assert (await ws(type="data"))["cellars"][0]["name"] == "Renamed elsewhere"

    await ws(type="delete_cellar", cellar_id=cellar)
    message = await _error(client, type="save_cellar", cellar_id=cellar, name="C",
                           shelves=loaded["shelves"], expected_updated_at=loaded["updated_at"])
    assert message == "Cellar not found", "an edit must not bring a deleted cellar back"


async def test_reorder_changes_only_the_order(hass: HomeAssistant, ws) -> None:
    await ws(type="save_cellar", name="A", shelves=[{"id": "a1", "capacity_front": 2}], display_order=0)
    await ws(type="save_cellar", name="B", shelves=[{"id": "b1", "capacity_front": 3}], display_order=1, bg_color="#556b2f")
    cellars = {c["name"]: c for c in (await ws(type="data"))["cellars"]}
    await ws(type="reorder_cellars", display_orders={cellars["A"]["id"]: 1, cellars["B"]["id"]: 0, "gone": 5})
    after = {c["name"]: c for c in (await ws(type="data"))["cellars"]}
    assert (after["A"]["display_order"], after["B"]["display_order"]) == (1, 0)
    assert after["B"]["shelves"] == cellars["B"]["shelves"]
    assert after["B"]["bg_color"] == "#556b2f"


@pytest.mark.parametrize(
    "image_path",
    ["javascript:alert(1)", "https://tracker.example/pixel.gif", "/local/wine_labels/../../secrets.yaml", "/local/other.jpg"],
)
async def test_label_image_must_be_an_upload(hass: HomeAssistant, ws, hass_ws_client, image_path: str) -> None:
    cellar = await add_cellar(ws)
    client = await hass_ws_client(hass)
    message = await _error(client, type="save_bottle", cellar_id=cellar, shelf_id="s1", lane="front",
                           position=1, wine_name="X", image_path=image_path)
    assert message == "Invalid label image"
    assert (await ws(type="data"))["bottles"] == []


async def test_bottle_keeps_an_image_path_it_already_had(hass: HomeAssistant, ws, entry) -> None:
    """Data from an older version may hold another form of path; editing keeps it."""
    store = hass.data[DOMAIN][entry.entry_id]["store"]
    cellar = await add_cellar(ws)
    data = await store.async_load()
    data["bottles"].append({"id": "old", "cellar_id": cellar, "shelf_id": "s1", "lane": "front",
                            "position": 1, "wine_name": "Old", "image_path": "/www/wine_labels/old.jpg"})
    await store.async_save(data)
    await save_bottle(ws, cellar, 1, bottle_id="old", wine_name="Old", image_path="/www/wine_labels/old.jpg", notes="n")
    assert (await ws(type="data"))["bottles"][0]["image_path"] == "/www/wine_labels/old.jpg"


@pytest.mark.parametrize("bg_color", ['red;" onmouseover="alert(1)', "url(x)", "#12345g"])
async def test_cellar_color_must_be_a_hex_color(hass: HomeAssistant, ws, hass_ws_client, bg_color: str) -> None:
    client = await hass_ws_client(hass)
    message = await _error(client, type="save_cellar", name="C", shelves=[{"id": "s1"}], bg_color=bg_color)
    assert message == "Invalid cellar color"


async def test_wine_name_is_required(hass: HomeAssistant, ws, hass_ws_client) -> None:
    cellar = await add_cellar(ws)
    client = await hass_ws_client(hass)
    message = await _error(client, type="save_bottle", cellar_id=cellar, shelf_id="s1", lane="front",
                           position=1, wine_name="   ")
    assert message == "Wine name is required"


async def test_another_vintage_keeps_its_own_photo(hass: HomeAssistant, ws, labels_dir: Path) -> None:
    """Each vintage has its own label: a 2005 photo, even of a bottle drunk long ago, is not a 2020's."""
    cellar = await add_cellar(ws)
    old = await save_bottle(ws, cellar, 1, wine_name="Margaux", producer="Ch", vintage=2005,
                            image_path=add_photo(labels_dir, "old.jpg"))
    await ws(type="consume_bottle", bottle_id=old["id"])
    fresh = await save_bottle(ws, cellar, 2, wine_name="Margaux", producer="Ch", vintage=2020,
                              image_path=add_photo(labels_dir, "new.jpg"))
    assert fresh["image_path"] != old["image_path"]
    assert photo_exists(labels_dir, fresh["image_path"])
    same = await save_bottle(ws, cellar, 3, wine_name="Margaux", producer="Ch", vintage=2020,
                             image_path=add_photo(labels_dir, "again.jpg"))
    assert same["image_path"] == fresh["image_path"], "the same vintage still shares its photo"


async def test_unusable_shelf_numbers_become_defaults(hass: HomeAssistant, ws) -> None:
    """No Python error text ("invalid literal for int()") reaches the card."""
    await ws(type="save_cellar", name="C", shelves=[{"id": "s1", "capacity_front": "abc", "capacity_back": "x"}])
    shelf = (await ws(type="data"))["cellars"][0]["shelves"][0]
    assert (shelf["capacity_front"], shelf["capacity_back"]) == (1, 0)


async def test_move_swap_and_their_checks(hass: HomeAssistant, ws, hass_ws_client) -> None:
    cellar = await add_cellar(ws)
    a = await save_bottle(ws, cellar, 1, wine_name="A")
    b = await save_bottle(ws, cellar, 2, wine_name="B")
    client = await hass_ws_client(hass)

    where = {"cellar_id": cellar, "shelf_id": "s1", "lane": "front"}
    assert await _error(client, type="move_bottle", bottle_id=a["id"], position=2, **where) == "Target slot is already occupied"
    assert await _error(client, type="move_bottle", bottle_id=a["id"], position=7, **where) == "Front position is out of range"
    assert await _error(client, type="move_bottle", bottle_id=a["id"], cellar_id=cellar, shelf_id="s1",
                        lane="back", position=1) == "This shelf has no back lane"
    await ws(type="move_bottle", bottle_id=a["id"], position=5, **where)
    await ws(type="swap_bottles", source_id=a["id"], dest_id=b["id"])
    positions = {x["wine_name"]: x["position"] for x in (await ws(type="data"))["bottles"]}
    assert positions == {"A": 2, "B": 5}
    assert await _error(client, type="swap_bottles", source_id=a["id"], dest_id=a["id"]) == "Cannot swap a bottle with itself"


async def test_restore_puts_the_bottle_back_with_its_id(hass: HomeAssistant, ws, hass_ws_client) -> None:
    cellar = await add_cellar(ws)
    bottle = await save_bottle(ws, cellar, 3, wine_name="A", notes="keep")
    consumed_id = (await ws(type="consume_bottle", bottle_id=bottle["id"]))["consumed_id"]
    restored = await ws(type="restore_consumed_bottle", consumed_id=consumed_id)
    assert restored["bottle_id"] == bottle["id"]
    data = await ws(type="data")
    assert data["consumed_bottles"] == []
    assert (data["bottles"][0]["position"], data["bottles"][0]["notes"]) == (3, "keep")

    consumed_id = (await ws(type="consume_bottle", bottle_id=bottle["id"]))["consumed_id"]
    await save_bottle(ws, cellar, 3, wine_name="Took the slot")
    client = await hass_ws_client(hass)
    assert await _error(client, type="restore_consumed_bottle", consumed_id=consumed_id) == "Target slot is already occupied"


async def test_shelves_cannot_shrink_under_their_bottles(hass: HomeAssistant, ws, hass_ws_client) -> None:
    await ws(type="save_cellar", name="C", shelves=[{"id": "s1", "capacity_front": 6, "capacity_back": 3},
                                                    {"id": "s2", "capacity_front": 2}])
    cellar = (await ws(type="data"))["cellars"][0]
    await ws(type="save_bottle", cellar_id=cellar["id"], shelf_id="s1", lane="front", position=5, wine_name="F")
    await ws(type="save_bottle", cellar_id=cellar["id"], shelf_id="s1", lane="back", position=2, wine_name="B")
    await ws(type="save_bottle", cellar_id=cellar["id"], shelf_id="s2", lane="front", position=1, wine_name="S")
    client = await hass_ws_client(hass)

    async def save(shelves):
        return await _error(client, type="save_cellar", cellar_id=cellar["id"], name="C", shelves=shelves)

    assert await save([{"id": "s1", "capacity_front": 4, "capacity_back": 3}, {"id": "s2", "capacity_front": 2}]) \
        == "Cannot shrink front capacity below existing bottle positions"
    assert await save([{"id": "s1", "capacity_front": 6, "capacity_back": 1}, {"id": "s2", "capacity_front": 2}]) \
        == "Cannot shrink back capacity below existing bottle positions"
    assert await save([{"id": "s1", "capacity_front": 6}, {"id": "s2", "capacity_front": 2}]) \
        == "Cannot remove back lane while bottles are stored there"
    assert await save([{"id": "s1", "capacity_front": 6, "capacity_back": 3}]) \
        == "Cannot remove a shelf that still contains bottles"


async def test_upload_accepts_only_images(hass: HomeAssistant, ws, hass_ws_client, labels_dir: Path) -> None:
    import base64

    jpeg = base64.b64encode(b"\xff\xd8\xff" + b"\0" * 100).decode()
    path = (await ws(type="upload_label_image", filename="evil.svg", data_base64=jpeg))["image_path"]
    assert path.startswith(LABELS) and path.endswith(".jpg"), "only image extensions are written"
    assert photo_exists(labels_dir, path)

    client = await hass_ws_client(hass)
    html = base64.b64encode(b"<html><script>alert(1)</script>").decode()
    assert await _error(client, type="upload_label_image", filename="a.jpg", data_base64=html) \
        == "Uploaded file is not a recognized image"
    assert await _error(client, type="upload_label_image", filename="a.jpg", data_base64="not base64!") \
        == "Uploaded data is not valid base64"
    with patch("custom_components.wine_cellar_manager.storage.MAX_IMAGE_BYTES", 10):
        assert (await _error(client, type="upload_label_image", filename="a.jpg", data_base64=jpeg)).startswith("Image is too large")
