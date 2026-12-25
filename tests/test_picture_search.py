"""Looking for label pictures on the web, against pages served by the test."""
from __future__ import annotations

import json
from pathlib import Path

import pytest
from aiohttp import web
from aiohttp.test_utils import TestServer
from homeassistant.core import HomeAssistant
from yarl import URL

from custom_components.wine_cellar_manager import picture_search

from .common import DOMAIN, photo_exists
from .test_gemini import fake_genai  # noqa: F401

WINE = {"wine_name": "Château Margaux", "producer": "", "vintage": 2015}
JPEG, PNG = b"\xff\xd8\xff", b"\x89PNG\r\n\x1a\n"


def _page(title: str, image: str = "", extra: str = "") -> str:
    meta = f'<meta property="og:image" content="{image}">' if image else ""
    return f"<html><head><title>{title}</title>{meta}{extra}</head><body><p>Hi</p></body></html>"


@pytest.fixture
async def site(hass: HomeAssistant, monkeypatch):
    """A web site on this computer, which the search is allowed to open here."""
    pages: dict[str, tuple[str | bytes, str]] = {}

    async def handle(request: web.Request) -> web.Response:
        if request.path.startswith("/to/"):
            raise web.HTTPFound(request.path[3:])
        if request.path not in pages:
            raise web.HTTPNotFound
        body, kind = pages[request.path]
        return web.Response(body=body.encode() if isinstance(body, str) else body, content_type=kind)

    app = web.Application()
    app.router.add_get("/{path:.*}", handle)
    server = TestServer(app)
    await server.start_server()
    monkeypatch.setattr(picture_search, "_is_allowed", lambda url: url.host == "127.0.0.1")
    yield pages, lambda path: str(server.make_url(path))
    await server.close()


@pytest.fixture
async def search(hass: HomeAssistant, entry, fake_genai: dict, ws):  # noqa: F811
    """Turn picture search on; returns a function that searches the given pages."""
    hass.config_entries.async_update_entry(entry, options={"gemini_api_key": "k", "picture_search": True})
    await hass.async_block_till_done()

    async def run(*addresses: str, wine: dict = WINE) -> list[dict]:
        fake_genai["answer"] = json.dumps({f"page_{n}": address for n, address in enumerate(addresses, 1)})
        return (await ws(type="find_label_pictures", wine=wine))["pictures"]

    run.seen = fake_genai
    return run


async def test_pictures_come_from_the_pages(hass: HomeAssistant, site, search, labels_dir: Path) -> None:
    pages, at = site
    product = {"@graph": [{"@type": ["Product"], "name": "Margaux 2015", "image": [{"url": "/shop.jpg"}]}]}
    pages |= {
        "/old": (_page("Ch. Margaux 2010", "/old.png"), "text/html"),
        "/shop": (_page("Shop", "/logo.png", f'<script type="application/ld+json">{json.dumps(product)}</script>'), "text/html"),
        "/copy": (_page("Margaux again", "/old.png?w=2"), "text/html"),
        "/old.png": (PNG + b"old", "image/png"),
        "/shop.jpg": (JPEG + b"shop", "image/jpeg"),
        "/logo.png": (PNG + b"logo", "image/png"),
    }
    found = await search(at("/old"), at("/to/shop"), at("/copy"), at("/missing"))
    # The right vintage first, a shop's own picture of the wine before the page's, and no picture twice.
    assert [(p["title"], p["right_vintage"], p["page"]) for p in found] == [
        ("Margaux 2015", True, at("/shop")), ("Ch. Margaux 2010", False, at("/old")),
    ]
    assert [p["image_path"].rsplit(".", 1)[1] for p in found] == ["jpg", "png"]
    assert all(photo_exists(labels_dir, p["image_path"]) for p in found)
    assert search.seen["config"]["tools"], "the search ran without Google Search"
    assert "about the 2015 vintage" in search.seen["contents"]


async def test_the_full_picture_is_preferred_to_a_small_copy(hass: HomeAssistant, site, search, labels_dir: Path, monkeypatch) -> None:
    pages, at = site
    monkeypatch.setattr(picture_search, "MAX_IMAGE_BYTES", 1000)
    pages |= {
        "/a": (_page("Margaux 2015", "/a.jpg?width=265&amp;height=265"), "text/html"),
        "/a.jpg": (JPEG + b"full", "image/jpeg"),
    }
    assert picture_search._full_size_first("https://x.example/a.jpg?width=265&height=265") == [
        "https://x.example/a.jpg", "https://x.example/a.jpg?width=265&height=265",
    ]
    assert picture_search._full_size_first("https://x.example/image?id=5&v=2") == ["https://x.example/image?id=5&v=2"]
    assert len(await search(at("/a"))) == 1


async def test_what_is_no_picture_of_the_wine_is_left_out(hass: HomeAssistant, site, search, monkeypatch) -> None:
    pages, at = site
    monkeypatch.setattr(picture_search, "MAX_IMAGE_BYTES", 1000)
    pages |= {
        "/other": (_page("Château Latour", "/a.jpg"), "text/html"),
        "/fake": (_page("Margaux", "/fake.jpg"), "text/html"),
        "/big": (_page("Margaux", "/big.jpg"), "text/html"),
        "/none": (_page("Margaux"), "text/html"),
        "/odd": (_page("Margaux", "javascript:alert(1)", '<script type="application/ld+json">{oops</script>'), "text/html"),
        "/a.jpg": (JPEG, "image/jpeg"),
        "/fake.jpg": ("<script>alert(1)</script>", "image/jpeg"),
        "/big.jpg": (JPEG + b"x" * 1000, "image/jpeg"),
    }
    assert await search(*(at(path) for path in ("/other", "/fake", "/big", "/none", "/odd"))) == []
    search.seen["sources"] = []
    assert await search("not a page") == []


@pytest.mark.parametrize(
    ("address", "allowed"),
    [
        ("https://www.saq.com/en/1", True),
        ("https://8.8.8.8/", True),
        ("http://www.saq.com/en/1", False),
        ("https://www.saq.com:8123/", False),
        ("https://192.168.1.1/", False),
        ("https://127.0.0.1/", False),
        ("https://169.254.169.254/latest", False),
        ("https://[::1]/", False),
        ("https://[::ffff:10.0.0.1]/", False),
        ("ftp://www.saq.com/", False),
        ("file:///etc/passwd", False),
    ],
)
def test_only_public_addresses_are_opened(address: str, allowed: bool) -> None:
    assert picture_search._is_allowed(URL(address)) is allowed


async def test_names_of_the_home_network_are_refused(hass: HomeAssistant, monkeypatch) -> None:
    async def resolve(self, host, port=0, family=0):
        return [{"host": address} for address in {"nas.example": ["192.168.1.5"], "mixed.example": ["8.8.8.8", "10.0.0.1"]}.get(host, ["8.8.8.8"])]

    monkeypatch.setattr(picture_search.ThreadedResolver, "resolve", resolve)
    resolver = picture_search._PublicResolver()
    assert await resolver.resolve("shop.example")
    for name in ("nas.example", "mixed.example"):
        with pytest.raises(OSError, match="not a public address"):
            await resolver.resolve(name)


async def test_a_redirect_to_the_home_network_is_not_followed(hass: HomeAssistant, site, search, monkeypatch) -> None:
    pages, at = site
    pages["/shop"] = (_page("Margaux", "/a.jpg"), "text/html")
    pages["/a.jpg"] = (JPEG, "image/jpeg")
    opened: list[str] = []

    def allowed(url: URL) -> bool:
        opened.append(url.path)
        return url.path.startswith("/to/")

    monkeypatch.setattr(picture_search, "_is_allowed", allowed)
    search.seen["sources"] = []
    assert await search(at("/to/shop")) == []
    assert opened == ["/to/shop", "/shop"]


async def test_search_is_refused_while_turned_off(hass: HomeAssistant, entry, fake_genai: dict, hass_ws_client) -> None:  # noqa: F811
    client = await hass_ws_client(hass)
    await client.send_json_auto_id({"type": f"{DOMAIN}/find_label_pictures", "wine": WINE})
    assert (await client.receive_json())["error"]["code"] == "not_enabled"
    assert not fake_genai["clients"]
