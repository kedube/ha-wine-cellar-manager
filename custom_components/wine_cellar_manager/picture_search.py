"""Pictures of a wine from the web pages an AI found for it.

The addresses come from an AI, and then from the pages themselves, so they can
point anywhere. Only public https addresses are opened, never one of the home
network, and only what really is an image is kept.
"""
from __future__ import annotations

import asyncio
import hashlib
import ipaddress
import json
import logging
import re
import socket
import unicodedata
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Any

import aiohttp
from aiohttp.abc import AbstractResolver
from aiohttp.resolver import ThreadedResolver
from homeassistant.core import HomeAssistant
from homeassistant.util.ssl import get_default_context
from yarl import URL

from .storage import MAX_IMAGE_BYTES, _detect_image_mime, async_get_store

_LOGGER = logging.getLogger(__name__)

MAX_PAGES = 10
MAX_PICTURES = 6
MAX_REDIRECTS = 5
# Enough for the head of any page and the product data shops put in the body.
MAX_PAGE_BYTES = 1536 * 1024
REQUEST_TIMEOUT = 10
# For all pages together: what is not there by then is left out.
TOTAL_TIMEOUT = 25

_HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; HomeAssistant)",
    "Accept-Language": "en,*;q=0.5",
}
_ACCEPT_PAGE = {"Accept": "text/html,application/xhtml+xml"}
# Without AVIF, which this integration does not store.
_ACCEPT_IMAGE = {"Accept": "image/webp,image/jpeg,image/png"}

# Words of wine names that do not tell one wine from another.
_GENERIC_WORDS = frozenset(
    "wine wines winery vin vins vino vini vinho vinhos wein weine weingut chateau domaine domaines "
    "bodega bodegas cantina cantine tenuta tenute quinta estate cave caves cellar cellars reserve "
    "reserva riserva grand grande gran cru cuvee rouge blanc blanche red white rose rosso bianco "
    "tinto blanco brut the les des del della delle dei von und and".split()
)


def _is_public(address: str) -> bool:
    """Whether an IP address is on the internet, not in the home network."""
    try:
        ip = ipaddress.ip_address(address)
    except ValueError:
        return False
    ip = getattr(ip, "ipv4_mapped", None) or ip
    return ip.is_global and not ip.is_multicast


class _PublicResolver(AbstractResolver):
    """Resolves names to public addresses only.

    Checked where the connection takes its address from, so a name cannot
    pass a check first and then lead somewhere else.
    """

    def __init__(self) -> None:
        self._resolver = ThreadedResolver()

    async def resolve(
        self, host: str, port: int = 0, family: socket.AddressFamily = socket.AF_INET
    ) -> list[Any]:
        found = await self._resolver.resolve(host, port, family)
        if not all(_is_public(entry["host"]) for entry in found):
            raise OSError(None, f"{host} is not a public address")
        return found

    async def close(self) -> None:
        await self._resolver.close()


def _is_allowed(url: URL) -> bool:
    """Whether an address may be opened (names are checked by _PublicResolver)."""
    if url.scheme != "https" or not url.host or url.port != 443:
        return False
    try:
        ipaddress.ip_address(url.host)
    except ValueError:
        # "127.1" and "2130706433" are addresses to the system, and skip the resolver.
        return not url.host.replace(".", "").isdigit()
    # An address instead of a name never reaches the resolver.
    return _is_public(url.host)


async def _async_get(
    session: aiohttp.ClientSession, address: str, accept: dict[str, str], max_bytes: int, cut: bool = False
) -> tuple[str, str | None, bytes] | None:
    """Return the final address, charset and content of a page or image.

    None when it is refused, missing or, unless cut, larger than max_bytes.
    Redirects are followed here, so that each address is checked.
    """
    url = URL(address)
    for _ in range(MAX_REDIRECTS + 1):
        if url.scheme == "http" and url.is_default_port():
            url = url.with_scheme("https")
        if not _is_allowed(url):
            _LOGGER.debug("Not opened: %s", url)
            return None
        async with session.get(url, headers=accept, allow_redirects=False) as response:
            location = response.headers.get("Location")
            if response.status in (301, 302, 303, 307, 308) and location:
                url = url.join(URL(location))
                continue
            if response.status != 200:
                _LOGGER.debug("%s answered %s", url, response.status)
                return None
            content = bytearray()
            async for chunk in response.content.iter_chunked(65536):
                content += chunk
                if len(content) > max_bytes:
                    if not cut:
                        return None
                    break
            return str(url), response.charset, bytes(content)
    return None


class _PageParser(HTMLParser):
    """Collects what a page says its title and main picture are."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.meta: dict[str, str] = {}
        self.title = ""
        self.data: list[str] = []
        self._inside = ""

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        values = {name: value or "" for name, value in attrs}
        self._inside = ""
        if tag == "meta":
            name = (values.get("property") or values.get("name") or "").lower()
            if name and values.get("content"):
                self.meta.setdefault(name, values["content"])
        elif tag == "title" and not self.title:
            self._inside = "title"
        elif tag == "script" and values.get("type", "").lower() == "application/ld+json":
            self._inside = "data"
            self.data.append("")

    def handle_endtag(self, tag: str) -> None:
        self._inside = ""

    def handle_data(self, data: str) -> None:
        if self._inside == "title":
            self.title += data
        elif self._inside == "data":
            self.data[-1] += data


def _products(node: Any) -> list[dict[str, Any]]:
    """The products described in a page's JSON-LD."""
    if isinstance(node, list):
        return [product for item in node for product in _products(item)]
    if not isinstance(node, dict):
        return []
    kinds = node.get("@type")
    if "Product" in (kinds if isinstance(kinds, list) else [kinds]):
        return [node]
    return _products(node.get("@graph")) + _products(node.get("mainEntity"))


def _image_address(image: Any) -> str:
    """The address in a JSON-LD image: a text, an ImageObject, or a list of them."""
    if isinstance(image, list):
        image = image[0] if image else None
    if isinstance(image, dict):
        image = image.get("contentUrl") or image.get("url")
    return image if isinstance(image, str) else ""


def _read_page(address: str, charset: str | None, content: bytes) -> tuple[str, list[str]]:
    """A page's title and the addresses of its main picture, best first (executor)."""
    try:
        text = content.decode(charset or "utf-8", errors="replace")
    except LookupError:
        text = content.decode("utf-8", errors="replace")
    parser = _PageParser()
    parser.feed(text)

    products: list[dict[str, Any]] = []
    for data in parser.data:
        try:
            products += _products(json.loads(data, strict=False))
        except (ValueError, RecursionError):
            continue
    # Several products: a list of wines, whose first picture is not this wine's.
    product = products[0] if len(products) == 1 else {}

    images: list[str] = []
    for image in (
        _image_address(product.get("image")),
        parser.meta.get("og:image:secure_url", ""),
        parser.meta.get("og:image", ""),
        parser.meta.get("twitter:image", ""),
    ):
        try:
            absolute = str(URL(address).join(URL(image.strip()))) if image.strip() else ""
        except ValueError:
            continue
        if absolute.startswith(("http://", "https://")) and absolute not in images:
            images.append(absolute)

    title = str(product.get("name") or "") or parser.meta.get("og:title", "") or parser.title
    return " ".join(title.split())[:160], images


def _full_size_first(image: str) -> list[str]:
    """Addresses to try for a picture: many shops name a small copy (…?width=265)."""
    url = URL(image)
    if any(re.search(r"^(w|h|sw|sh|wid|hei)$|width|height|size|resize", name, re.I) for name in url.query):
        return [str(url.with_query(None)), image]
    return [image]


def _words(text: str) -> set[str]:
    """The words of a text, without capitals and accents."""
    plain = unicodedata.normalize("NFKD", text).casefold()
    return set(re.findall(r"\w+", "".join(c for c in plain if not unicodedata.combining(c))))


def _is_about(wine: dict[str, Any], title: str, address: str) -> bool:
    """Whether a page can be about the wine: it has a word of its name or producer."""
    wanted = _words(f"{wine.get('wine_name') or ''} {wine.get('producer') or ''}")
    telling = {word for word in wanted - _GENERIC_WORDS if len(word) > 2 and not word.isdigit()}
    return bool((telling or wanted) & _words(f"{title} {URL(address).path}"))


@dataclass
class _Picture:
    content: bytes = field(repr=False)
    page: str
    title: str
    right_vintage: bool


async def _async_page_picture(
    hass: HomeAssistant, session: aiohttp.ClientSession, page: str, wine: dict[str, Any]
) -> _Picture | None:
    """The main picture of one page, if the page is about the wine."""
    try:
        if not (found := await _async_get(session, page, _ACCEPT_PAGE, MAX_PAGE_BYTES, cut=True)):
            return None
        address, charset, content = found
        title, images = await hass.async_add_executor_job(_read_page, address, charset, content)
        if not _is_about(wine, title, address):
            _LOGGER.debug("Not about this wine: %s (%s)", address, title)
            return None
        for image in (copy for found_image in images for copy in _full_size_first(found_image)):
            picture = await _async_get(session, image, _ACCEPT_IMAGE, MAX_IMAGE_BYTES)
            if picture and _detect_image_mime(picture[2]):
                vintage = str(wine.get("vintage") or "")
                right = bool(vintage) and vintage in _words(f"{title} {URL(address).path}")
                return _Picture(picture[2], address, title, right)
    except (aiohttp.ClientError, OSError, ValueError) as err:
        # Sites that are down or refuse such requests are common: the others do.
        _LOGGER.debug("No picture from %s: %r", page, err)
    return None


def _digest(content: bytes) -> str:
    return hashlib.sha256(content).hexdigest()


async def async_find_pictures(
    hass: HomeAssistant, pages: list[str], wine: dict[str, Any]
) -> list[dict[str, Any]]:
    """Save the pictures of these pages as label uploads; return what they are.

    Like any upload, the ones not saved with a bottle are deleted after a day.
    """
    pages = list(dict.fromkeys(pages))[:MAX_PAGES]
    if not pages:
        return []
    connector = aiohttp.TCPConnector(resolver=_PublicResolver(), ssl=get_default_context())
    async with aiohttp.ClientSession(
        connector=connector,
        headers=_HEADERS,
        cookie_jar=aiohttp.DummyCookieJar(),
        timeout=aiohttp.ClientTimeout(total=REQUEST_TIMEOUT),
    ) as session:
        tasks = [
            asyncio.ensure_future(_async_page_picture(hass, session, page, wine)) for page in pages
        ]
        try:
            await asyncio.wait(tasks, timeout=TOTAL_TIMEOUT)
        finally:
            for task in tasks:
                task.cancel()
        found = await asyncio.gather(*tasks, return_exceptions=True)

    pictures = [picture for picture in found if isinstance(picture, _Picture)]
    # Those of the right vintage first, else in the AI's order.
    pictures.sort(key=lambda picture: not picture.right_vintage)
    store = async_get_store(hass)
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for picture in pictures:
        digest = await hass.async_add_executor_job(_digest, picture.content)
        if digest in seen or len(result) == MAX_PICTURES:
            continue
        seen.add(digest)
        kind = (_detect_image_mime(picture.content) or "image/jpeg").removeprefix("image/")
        result.append(
            {
                "image_path": await store.async_store_label_image(
                    f"found_picture.{kind.replace('jpeg', 'jpg')}", picture.content
                ),
                "page": picture.page,
                "site": (URL(picture.page).host or "").removeprefix("www."),
                "title": picture.title,
                "right_vintage": picture.right_vintage,
            }
        )
    return result
