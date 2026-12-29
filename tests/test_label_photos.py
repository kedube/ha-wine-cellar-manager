"""Who can see the label photos, and how those of older versions are moved."""
from __future__ import annotations

import errno
import os
from datetime import timedelta
from pathlib import Path
from unittest.mock import patch

import pytest
from homeassistant.components.http.auth import async_sign_path
from homeassistant.core import HomeAssistant

from custom_components.wine_cellar_manager.storage import move_old_labels

from .common import (
    DOMAIN,
    LABELS,
    MockConfigEntry,
    add_cellar,
    add_photo,
    photo_exists,
    save_bottle,
)

OLD = "/local/wine_labels/"
JPEG = b"\xff\xd8\xff"


@pytest.fixture
def old_dir(hass: HomeAssistant, labels_dir: Path) -> Path:
    """Where versions up to 2.7.2 kept the photos."""
    path = Path(hass.config.path("www", "wine_labels"))
    path.mkdir(parents=True)
    return path


async def test_a_photo_needs_a_login(
    hass: HomeAssistant, entry, labels_dir: Path, hass_client, hass_client_no_auth, hass_read_only_access_token
) -> None:
    photo = add_photo(labels_dir, "Château d'Yquem 100%.jpg")
    address = LABELS + "Ch%C3%A2teau%20d'Yquem%20100%25.jpg"
    stranger = await hass_client_no_auth()
    assert (await stranger.get(address)).status == 401
    assert (await stranger.get(photo.replace(LABELS, OLD))).status == 404

    for client in (await hass_client(), await hass_client(hass_read_only_access_token)):
        response = await client.get(address)
        assert response.status == 200
        assert await response.read() == JPEG + "Château d'Yquem 100%.jpg".encode()
        assert response.headers["Content-Type"] == "image/jpeg"
        # Never by a proxy, which would hand it to anyone.
        assert response.headers["Cache-Control"].startswith("private")


async def test_a_signed_address_opens_only_its_photo(
    hass: HomeAssistant, entry, labels_dir: Path, hass_client_no_auth
) -> None:
    """For the photo in a tab of its own, and in the media browser."""
    add_photo(labels_dir, "é a.jpg")
    add_photo(labels_dir, "é b.jpg")
    signed = async_sign_path(hass, f"{LABELS}%C3%A9%20a.jpg", timedelta(minutes=1), use_content_user=True)
    stranger = await hass_client_no_auth()
    assert (await stranger.get(signed)).status == 200
    assert (await stranger.get(signed.replace(" a.jpg", " b.jpg"))).status == 401


@pytest.mark.parametrize("name", ["missing.jpg", "notes.txt", "fake.jpg", "..%2F..%2Fsecrets.yaml", "%2Fetc%2Fhosts", "link.jpg"])
async def test_only_photos_are_served(hass: HomeAssistant, entry, labels_dir: Path, hass_client, name: str) -> None:
    secrets = Path(hass.config.path("secrets.yaml"))
    secrets.write_bytes(JPEG + b"api_password: hunter2")
    (labels_dir / "notes.txt").write_text("not a photo")
    (labels_dir / "fake.jpg").write_text("<script>alert(1)</script>")
    (labels_dir / "link.jpg").symlink_to(secrets)
    response = await (await hass_client()).get(LABELS + name)
    # 400: Home Assistant refuses such an address by itself.
    assert response.status == (400 if name.startswith("..") else 404)
    # Asked for again once it is there.
    assert "Cache-Control" not in response.headers


async def test_photos_of_an_older_version_are_moved(
    hass: HomeAssistant, dependencies, old_dir: Path, labels_dir: Path, hass_storage, hass_client_no_auth, hass_client
) -> None:
    (old_dir / "a_1700000000_0000000a.jpg").write_bytes(JPEG + b"a")
    (old_dir / "mine.PNG").write_bytes(b"\x89PNG\r\n\x1a\n")
    (old_dir / "notes.txt").write_text("the owner's own")
    bottle = {"cellar_id": "c", "shelf_id": "s", "lane": "front", "wine_name": "W", "wine_type": "red"}
    hass_storage[f"{DOMAIN}.data"] = {
        "version": 2, "minor_version": 1, "key": f"{DOMAIN}.data",
        "data": {
            "version": 2,
            "cellars": [{"id": "c", "name": "C", "shelves": [{"id": "s", "capacity_front": 6}]}],
            "bottles": [
                {**bottle, "id": "1", "position": 1, "image_path": f"{OLD}a_1700000000_0000000a.jpg", "label_checked": True},
                {**bottle, "id": "2", "position": 2, "image_path": "/www/wine_labels/mine.PNG"},
                {**bottle, "id": "3", "position": 3, "image_path": "/local/elsewhere.jpg"},
            ],
            "consumed_bottles": [{**bottle, "id": "4", "image_path": f"{OLD}a_1700000000_0000000a.jpg"}],
            "wishlist": [{"id": "5", "wine_name": "X", "image_path": f"{OLD}mine.PNG"}],
        },
    }
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={"title": "C"}, options={}, minor_version=2)
    entry.add_to_hass(hass)
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()

    data = await hass.data[DOMAIN][entry.entry_id]["store"].async_get_cached()
    first, mine = f"{LABELS}a_1700000000_0000000a.jpg", f"{LABELS}mine.PNG"
    assert [b["image_path"] for b in data["bottles"]] == [first, mine, "/local/elsewhere.jpg"]
    assert [data["consumed_bottles"][0]["image_path"], data["wishlist"][0]["image_path"]] == [first, mine]
    assert data["bottles"][0]["label_checked"]
    # The sweep of unused photos ran, too.
    assert photo_exists(labels_dir, first)
    assert photo_exists(labels_dir, mine)
    assert [path.name for path in old_dir.iterdir()] == ["notes.txt"]
    assert (await (await hass_client()).get(first)).status == 200
    assert (await (await hass_client_no_auth()).get(f"{OLD}a_1700000000_0000000a.jpg")).status == 404

    # A backup made before the update brings one back.
    (old_dir / "notes.txt").unlink()
    (old_dir / "b.jpg").write_bytes(JPEG)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert photo_exists(labels_dir, f"{LABELS}b.jpg")
    assert not old_dir.exists()


def test_photos_are_moved_to_another_disk(tmp_path: Path, caplog) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    (old / "a.jpg").write_bytes(JPEG)
    os.utime(old / "a.jpg", (1_700_000_000, 1_700_000_000))
    replace = os.replace

    def across_disks(source, target):
        if Path(source).parent != Path(target).parent:
            raise OSError(errno.EXDEV, "Invalid cross-device link")
        replace(source, target)

    with patch("os.replace", side_effect=across_disks):
        move_old_labels(str(old), str(new))
    assert [path.name for path in new.iterdir()] == ["a.jpg"]
    # The sweep of unused photos goes by it.
    assert (new / "a.jpg").stat().st_mtime == 1_700_000_000
    assert not old.exists()
    assert not caplog.records


def test_a_photo_that_cannot_be_moved_does_not_stop_the_others(tmp_path: Path, caplog) -> None:
    old, new = tmp_path / "old", tmp_path / "new"
    old.mkdir()
    for name in ("a.jpg", "b.jpg", "c.jpg"):
        (old / name).write_bytes(JPEG)
    unlink = os.unlink

    def keep_b(path, *args, **kwargs):
        if Path(path).name == "b.jpg":
            raise PermissionError(errno.EACCES, "Permission denied")
        unlink(path, *args, **kwargs)

    with patch("os.replace", side_effect=[PermissionError(errno.EACCES, "x"), None] * 3), patch(
        "os.unlink", side_effect=keep_b
    ):
        move_old_labels(str(old), str(new))
    assert [path.name for path in old.iterdir()] == ["b.jpg"]
    assert "can be opened without logging in" in caplog.text
    assert "Permission denied" in caplog.text

    caplog.clear()
    move_old_labels(str(old), str(new))
    assert (new / "b.jpg").is_file()
    assert not old.exists()
    assert not caplog.records


async def test_a_card_from_before_the_update_can_still_save(hass: HomeAssistant, ws, labels_dir: Path) -> None:
    """A page that is still open sends the addresses it knows."""
    cellar = await add_cellar(ws)
    photo = add_photo(labels_dir, "a.jpg")
    bottle = await save_bottle(ws, cellar, 1, wine_name="W", image_path=photo)
    old = bottle["image_path"].replace(LABELS, OLD)
    bottle = await save_bottle(ws, cellar, 1, bottle_id=bottle["id"], wine_name="W", image_path=old, notes="n")
    assert (bottle["image_path"], bottle["notes"]) == (old.replace(OLD, LABELS), "n")
    assert photo_exists(labels_dir, bottle["image_path"])
    assert await ws(type="replace_label_images", photos={old: ""}) == {"replaced": 0}
    assert (await ws(type="data"))["bottles"][0]["label_checked"]
