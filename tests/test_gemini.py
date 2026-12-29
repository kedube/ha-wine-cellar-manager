"""Label reading with Gemini, against a fake google.genai."""
from __future__ import annotations

import json
import sys
import types
from pathlib import Path

import pytest
from homeassistant.core import HomeAssistant

from .common import DOMAIN, LABELS, add_cellar, add_photo, photo_exists, save_bottle


@pytest.fixture
def fake_genai(monkeypatch) -> dict:
    """Replace google.genai; records the image bytes it is sent and its clients.

    seen["answer"] is the text the model answers with, seen["sources"] the web
    pages a Google Search grounded answer cites, and seen["config"] and
    seen["contents"] the last request's config and contents.
    """
    seen: dict = {
        "clients": [],
        "answer": json.dumps({"wine_name": "Margaux 750 ml", "alcohol_pct": 13.5, "serving_temp": 17}),
        "sources": ["https://www.saq.com/fr/123"],
    }

    class Part:
        @staticmethod
        def from_bytes(data, mime_type):
            seen["bytes"], seen["mime"] = data, mime_type
            return "part"

    class Models:
        def generate_content(self, **kwargs):
            seen["config"] = kwargs.get("config")
            seen["contents"] = kwargs["contents"]
            metadata = types.SimpleNamespace(grounding_chunks=list(seen["sources"]))
            return types.SimpleNamespace(
                text=seen["answer"],
                candidates=[types.SimpleNamespace(grounding_metadata=metadata)],
            )

    class Client:
        def __init__(self, api_key, http_options=None):
            self.http_options = http_options
            self.closed = False
            self.models = Models()
            seen["clients"].append(self)

        def close(self):
            self.closed = True

    genai_types = types.SimpleNamespace(
        Part=Part,
        GenerateContentConfig=lambda **kwargs: kwargs,
        HttpOptions=lambda **kwargs: kwargs,
        Tool=lambda **kwargs: kwargs,
        GoogleSearch=lambda **kwargs: {"google_search": True},
    )
    genai = types.ModuleType("google.genai")
    genai.types = genai_types
    genai.Client = Client
    google = sys.modules.get("google") or types.ModuleType("google")
    monkeypatch.setattr(google, "genai", genai, raising=False)
    monkeypatch.setitem(sys.modules, "google", google)
    monkeypatch.setitem(sys.modules, "google.genai", genai)
    monkeypatch.setitem(sys.modules, "google.genai.types", genai_types)
    return seen


@pytest.fixture
async def gemini_entry(hass: HomeAssistant, entry):
    hass.config_entries.async_update_entry(entry, options={**entry.options, "gemini_api_key": "k"})
    await hass.async_block_till_done()
    return entry


async def test_vision_reads_label_from_config_dir(
    hass: HomeAssistant, gemini_entry, labels_dir: Path, fake_genai: dict
) -> None:
    from custom_components.wine_cellar_manager.gemini_vision import (
        async_analyze_wine,
    )

    result = await async_analyze_wine(hass, image_path=add_photo(labels_dir, "label.jpg"))
    assert fake_genai["bytes"].startswith(b"\xff\xd8\xff")
    assert fake_genai["mime"] == "image/jpeg"
    suggestion = result["suggestion"]
    assert suggestion["wine_name"] == "Margaux"
    assert suggestion["alcohol_pct"] == 13.5
    assert suggestion["serving_temp"] == 17


async def test_analyze_command_reads_label(
    hass: HomeAssistant, gemini_entry, labels_dir: Path, fake_genai: dict, ws
) -> None:
    """The card's analyze command loads the Gemini module and reads the label."""
    result = await ws(type="unified_analyze", image_path=add_photo(labels_dir, "label.jpg"))
    assert result["suggestion"]["wine_name"] == "Margaux"
    assert fake_genai["mime"] == "image/jpeg"


@pytest.mark.parametrize("path", ["/config/secrets.yaml", f"{LABELS}../../secrets.yaml", f"{LABELS}/etc/hosts"])
async def test_vision_refuses_files_outside_labels(
    hass: HomeAssistant, gemini_entry, labels_dir: Path, fake_genai: dict, path: str
) -> None:
    from custom_components.wine_cellar_manager.gemini_vision import (
        async_analyze_wine,
    )

    Path(hass.config.path("secrets.yaml")).write_text("api_password: hunter2")
    with pytest.raises(ValueError):
        await async_analyze_wine(hass, image_path=path)
    assert "bytes" not in fake_genai, "a file outside the label photos was read and sent to Gemini"


async def _raw(client, **msg) -> dict:
    msg["type"] = f"{DOMAIN}/{msg['type']}"
    await client.send_json_auto_id(msg)
    return await client.receive_json()


async def test_analyze_cannot_delete_a_label_still_in_use(
    hass: HomeAssistant, ws, labels_dir: Path, hass_ws_client
) -> None:
    """A path that only *contains* "temp_barcode_" is not a scan photo."""
    cellar = await add_cellar(ws)
    bottle = await save_bottle(ws, cellar, 1, wine_name="Margaux",
                               image_path=add_photo(labels_dir, "up.jpg"))
    photo = bottle["image_path"]
    client = await hass_ws_client(hass)

    await _raw(client, type="unified_analyze",
               image_path=f"{LABELS}temp_barcode_x/../{photo[len(LABELS):]}")
    # A photo would be deleted just after the reply is sent.
    await hass.async_block_till_done(wait_background_tasks=True)

    assert photo_exists(labels_dir, photo), "a label still used by a bottle was deleted"


@pytest.mark.parametrize("barcode", ["", "0123"], ids=["scan", "scan-and-barcode"])
async def test_scan_photo_is_deleted_after_analysis(
    hass: HomeAssistant, gemini_entry, labels_dir: Path, fake_genai: dict, ws, barcode: str
) -> None:
    fake_genai["answer"] = json.dumps({"barcode": "0123", "wine_name": "Margaux"})
    scan = add_photo(labels_dir, "temp_barcode_scan_1700000000_0000000b.jpg")
    await ws(type="unified_analyze", image_path=scan, barcode=barcode)
    # The photo is deleted just after the reply is sent.
    await hass.async_block_till_done(wait_background_tasks=True)
    assert not photo_exists(labels_dir, scan)


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Cabernet-Sauvignon, Merlot", "Cabernet-Sauvignon, Merlot"),
        ("Pinot Noir", "Pinot Noir"),
        ("Grenache, Syrah, Mourvèdre", "Grenache, Syrah, Mourvèdre"),
        ("Grenache-Syrah-Mourvèdre", "Grenache, Syrah, Mourvèdre"),
        ("Mourvèdre-Syrah", "Mourvèdre, Syrah"),
        ("shiraz / cabernet sauvignon", "Syrah, Cabernet sauvignon"),
        ("Chardonnay and Pinot Noir", "Chardonnay, Pinot Noir"),
        ("Pinot-Gris", "Pinot-Gris"),
        ("Grenache-Blanc, Roussanne", "Grenache-Blanc, Roussanne"),
        ("Touriga-Nacional", "Touriga-Nacional"),
        ("Syrah-Grenache", "Syrah, Grenache"),
        ("", ""),
    ],
)
def test_varietal_suggestion_keeps_grape_names(raw: str, expected: str) -> None:
    from custom_components.wine_cellar_manager.websocket_api import (
        _normalize_label_suggestion,
    )

    assert _normalize_label_suggestion({"varietal": raw}, "")["varietal"] == expected


@pytest.mark.parametrize(("raw", "expected"), [("Rose", "rosé"), ("rosé", "rosé"), ("Rosato", "rosé"), ("blue", "other")])
def test_wine_type_suggestion(raw: str, expected: str) -> None:
    from custom_components.wine_cellar_manager.websocket_api import (
        _normalize_label_suggestion,
    )

    assert _normalize_label_suggestion({"wine_type": raw}, "")["wine_type"] == expected


async def test_one_client_with_a_timeout_closed_on_unload(
    hass: HomeAssistant, gemini_entry, labels_dir: Path, fake_genai: dict, ws
) -> None:
    await ws(type="unified_analyze", image_path=add_photo(labels_dir, "a.jpg"))
    await ws(type="unified_analyze", barcode="0123")
    assert len(fake_genai["clients"]) == 1, "a new client (and connection pool) per request"
    client = fake_genai["clients"][0]
    assert client.http_options == {"timeout": 60_000}

    await hass.config_entries.async_unload(gemini_entry.entry_id)
    assert client.closed


@pytest.mark.parametrize("answer", [None, "", "[1, 2]"], ids=["blocked", "empty", "not-an-object"])
async def test_unusable_answer_gives_a_clear_error(
    hass: HomeAssistant, gemini_entry, labels_dir: Path, fake_genai: dict, ws, hass_ws_client, answer
) -> None:
    fake_genai["answer"] = answer
    client = await hass_ws_client(hass)
    reply = await _raw(client, type="unified_analyze", image_path=add_photo(labels_dir, "a.jpg"))
    assert reply["error"]["code"] == "analyze_failed"
    assert reply["error"]["message"].startswith("Gemini API call failed: Gemini returned")


async def test_barcode_lookup_searches_the_web(
    hass: HomeAssistant, gemini_entry, fake_genai: dict, ws
) -> None:
    """A barcode means nothing to the model by itself: it is looked up."""
    fake_genai["answer"] = "```json\n" + json.dumps(
        {"wine_name": "Margaux", "producer": "Ch", "made_up": 1, "vintage": 2015, "aging_start_year": 2025}
    ) + "\n```"
    result = await ws(type="unified_analyze", barcode="0123")
    assert fake_genai["config"]["tools"], "the barcode lookup ran without Google Search"
    assert result["suggestion"]["wine_name"] == "Margaux"
    assert "made_up" not in result["suggestion"]
    # The same barcode is used for several vintages.
    assert result["suggestion"]["vintage"] is None
    assert result["suggestion"]["aging_start_year"] is None


@pytest.mark.parametrize(
    ("answer", "sources"),
    [
        (json.dumps({"wine_name": "Invented"}), []),
        (json.dumps({"wine_name": None, "producer": None}), ["https://www.saq.com/"]),
        ("I could not find a wine with this barcode.", ["https://www.saq.com/"]),
    ],
    ids=["no-source", "nothing-found", "prose"],
)
async def test_barcode_lookup_without_a_source_finds_nothing(
    hass: HomeAssistant, gemini_entry, fake_genai: dict, ws, answer: str, sources: list
) -> None:
    """An answer no web page backs came from memory: the card is told nothing was found."""
    fake_genai["answer"], fake_genai["sources"] = answer, sources
    result = await ws(type="unified_analyze", barcode="0123")
    assert result == {"suggestion": None, "not_found": True, "official_image_path": None}


DETAILS = {
    "producer": "Château Margaux", "varietal": ["Cabernet Sauvignon", "Merlot"], "wine_type": "red",
    "price": 950, "saq_url": "https://www.saq.com/fr/1", "aging_start_year": 2025, "aging_end_year": 2050,
    "vintage": 2009,
}


async def test_a_typed_in_wine_is_looked_up(hass: HomeAssistant, gemini_entry, fake_genai: dict, ws) -> None:
    fake_genai["answer"] = json.dumps(DETAILS)
    result = await ws(type="unified_analyze", wine={"wine_name": 'Margaux "{x}"', "vintage": 2015, "wine_type": "unset"})
    assert fake_genai["config"]["tools"], "the lookup ran without Google Search"
    assert '{"wine_name": "Margaux \\"{x}\\"", "vintage": 2015}' in fake_genai["contents"]
    assert "drinking window of the 2015 vintage" in fake_genai["contents"]
    suggestion = result["suggestion"]
    assert suggestion["varietal"] == "Cabernet Sauvignon, Merlot"
    assert (suggestion["price"], suggestion["saq_url"]) == (950, "https://www.saq.com/fr/1")
    assert (suggestion["aging_start_year"], suggestion["aging_end_year"]) == (2025, 2050)
    # The vintage is the owner's to give.
    assert suggestion["vintage"] is None


async def test_a_wine_known_from_memory_has_no_price(hass: HomeAssistant, gemini_entry, fake_genai: dict, ws) -> None:
    """The grape of a wine can come from the model's memory, today's price cannot."""
    fake_genai["answer"], fake_genai["sources"] = json.dumps(DETAILS), []
    suggestion = (await ws(type="unified_analyze", wine={"wine_name": "Margaux"}))["suggestion"]
    assert suggestion["producer"] == "Château Margaux"
    assert (suggestion["price"], suggestion["saq_url"]) == (None, None)
    # No vintage, no drinking window.
    assert (suggestion["aging_start_year"], suggestion["aging_end_year"]) == (None, None)


@pytest.mark.parametrize("answer", ["{}", '{"producer": null}', "I do not know this wine."])
async def test_an_unknown_wine_is_not_found(
    hass: HomeAssistant, gemini_entry, fake_genai: dict, ws, answer: str
) -> None:
    fake_genai["answer"] = answer
    assert await ws(type="unified_analyze", wine={"wine_name": "Nope"}) == {"suggestion": None, "not_found": True}


async def test_a_wine_needs_a_name_to_be_looked_up(
    hass: HomeAssistant, gemini_entry, fake_genai: dict, hass_ws_client
) -> None:
    reply = await _raw(await hass_ws_client(hass), type="unified_analyze", wine={"wine_name": " "})
    assert reply["error"]["code"] == "missing_data"
    assert not fake_genai["clients"]


async def test_an_existing_photo_can_be_framed_without_reading_it(
    hass: HomeAssistant, gemini_entry, labels_dir: Path, fake_genai: dict, ws
) -> None:
    fake_genai["answer"] = json.dumps({"letters_point": "down", "label_left": 100, "label_top": 200, "label_right": 600, "label_bottom": 700})
    result = await ws(type="unified_analyze", image_path=add_photo(labels_dir, "label.jpg"), frame_only=True)
    assert result == {"label_frame": {"rotate": 180, "box": [0.1, 0.2, 0.6, 0.7]}}
    assert set(fake_genai["config"]["response_schema"].model_fields) == {
        "letters_point", "label_left", "label_top", "label_right", "label_bottom",
    }


async def test_scanned_barcode_keeps_only_digits(
    hass: HomeAssistant, gemini_entry, labels_dir: Path, fake_genai: dict, ws
) -> None:
    fake_genai["answer"] = json.dumps({"barcode": "0 12345-67890 5"})
    scan = add_photo(labels_dir, "temp_barcode_scan_1700000000_0000000c.jpg")
    result = await ws(type="unified_analyze", image_path=scan)
    assert result["suggestion"] == {"barcode": "012345678905"}


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("Margaux 750 mL", "Margaux"),
        ("Margaux (1.5L)", "Margaux"),
        ("Cuvée Prestige - 75cl", "Cuvée Prestige"),
        ("Clos 1865", "Clos 1865"),
    ],
)
def test_bottle_size_is_dropped_from_the_name(raw: str, expected: str) -> None:
    from custom_components.wine_cellar_manager.websocket_api import (
        _normalize_label_suggestion,
    )

    assert _normalize_label_suggestion({"wine_name": raw}, "")["wine_name"] == expected


@pytest.mark.parametrize(
    ("answer", "frame"),
    [
        # Upright, filling part of the photo: only cropped.
        (
            {"letters_point": "up", "label_left": 200, "label_top": 100, "label_right": 800, "label_bottom": 900},
            {"rotate": 0, "box": [0.2, 0.1, 0.8, 0.9]},
        ),
        # A bottle lying on its side: its label's left edge comes to the top.
        (
            {"letters_point": "Left", "label_left": 300, "label_top": 250, "label_right": 700, "label_bottom": 750},
            {"rotate": 90, "box": [0.3, 0.25, 0.7, 0.75]},
        ),
        # Edges at the side of the photo: an AI Task leaves zeros out.
        ({"label_right": 600, "label_bottom": 500}, {"rotate": 0, "box": [0, 0, 0.6, 0.5]}),
        # A box that makes no sense is no reason not to turn the photo.
        (
            {"letters_point": "down", "label_left": 800, "label_top": 100, "label_right": 200, "label_bottom": 900},
            {"rotate": 180, "box": None},
        ),
        # Pixels instead of thousandths, a speck, or nothing at all.
        ({"label_left": 400, "label_top": 300, "label_right": 1200, "label_bottom": 1500}, None),
        ({"label_left": 500, "label_top": 500, "label_right": 510, "label_bottom": 900}, None),
        ({"letters_point": "up", "label_left": "?", "label_right": None}, None),
        ({}, None),
    ],
)
async def test_reading_says_how_to_frame_the_photo(
    hass: HomeAssistant, gemini_entry, labels_dir: Path, fake_genai: dict, ws, answer: dict, frame: dict | None
) -> None:
    fake_genai["answer"] = json.dumps({"wine_name": "Margaux", **answer})
    result = await ws(type="unified_analyze", image_path=add_photo(labels_dir, "label.jpg"))
    assert result["label_frame"] == frame
    # For the photo only: nothing of it is offered as a detail of the wine.
    assert not {"letters_point", "label_left"} & set(result["suggestion"])
