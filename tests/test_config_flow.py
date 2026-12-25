"""Config and options flows."""
from __future__ import annotations

from unittest.mock import patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.data_entry_flow import FlowResultType

from .common import DOMAIN, MockConfigEntry


async def test_user_flow_creates_entry(hass: HomeAssistant, dependencies) -> None:
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": "user"})
    assert result["type"] is FlowResultType.FORM
    with patch("custom_components.wine_cellar_manager.async_setup_entry", return_value=True):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"title": "  "})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert result["title"] == "Wine Cellar Manager"
    # No model: the entry follows the default, whatever later versions make it.
    assert result["options"] == {"gemini_api_key": ""}


async def test_options_form_has_only_gemini_settings(hass: HomeAssistant, entry) -> None:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    assert result["type"] is FlowResultType.FORM
    assert {str(key) for key in result["data_schema"].schema} == {
        "gemini_api_key", "gemini_model", "lookup_site", "picture_search",
    }


async def test_api_key_can_be_cleared(hass: HomeAssistant, entry) -> None:
    hass.config_entries.async_update_entry(entry, options={**entry.options, "gemini_api_key": "old"})
    await hass.async_block_till_done()
    result = await hass.config_entries.options.async_init(entry.entry_id)
    # The frontend leaves an emptied optional field out of the submission.
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        result = await hass.config_entries.options.async_configure(
            result["flow_id"], {"gemini_model": "gemini-3.6-flash"}
        )
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"gemini_api_key": ""}
    assert hass.services.has_service(DOMAIN, "rebuild_ready")


async def _submit_options(hass: HomeAssistant, entry, user_input: dict) -> dict:
    result = await hass.config_entries.options.async_init(entry.entry_id)
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        result = await hass.config_entries.options.async_configure(result["flow_id"], user_input)
        await hass.async_block_till_done()
    return result


async def test_chosen_model_is_kept_and_prefix_dropped(hass: HomeAssistant, entry) -> None:
    result = await _submit_options(hass, entry, {"gemini_api_key": "k", "gemini_model": "models/gemini-9-pro"})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"gemini_api_key": "k", "gemini_model": "gemini-9-pro"}


@pytest.mark.parametrize(
    ("user_input", "field", "error"),
    [
        ({"gemini_api_key": "https://generativelanguage.googleapis.com/?key=x"}, "gemini_api_key", "invalid_api_key"),
        ({"gemini_model": "https://example.com/model"}, "gemini_model", "invalid_model"),
        ({"gemini_model": "gemini 3"}, "gemini_model", "invalid_model"),
        ({"lookup_site": "my wine shop"}, "lookup_site", "invalid_site"),
    ],
)
async def test_bad_options_are_explained_not_rewritten(
    hass: HomeAssistant, entry, user_input: dict, field: str, error: str
) -> None:
    before = dict(entry.options)
    result = await _submit_options(hass, entry, user_input)
    assert result["type"] is FlowResultType.FORM
    assert result["errors"] == {field: error}
    assert dict(entry.options) == before


async def test_picture_search_is_off_until_chosen(hass: HomeAssistant, entry, ws) -> None:
    assert (await ws(type="data"))["picture_search"] is False
    await _submit_options(hass, entry, {"gemini_api_key": "k", "picture_search": True})
    assert entry.options == {"gemini_api_key": "k", "picture_search": True}
    assert (await ws(type="data"))["picture_search"] is True
    await _submit_options(hass, entry, {"gemini_api_key": "k", "picture_search": False})
    assert entry.options == {"gemini_api_key": "k"}
    # It cannot work without an AI.
    await _submit_options(hass, entry, {"picture_search": True})
    assert (await ws(type="data"))["picture_search"] is False


@pytest.mark.parametrize(
    ("stored", "expected"),
    [
        ({"gemini_api_key": "k", "gemini_model": "gemini-2.5-flash"}, {"gemini_api_key": "k"}),
        ({"gemini_api_key": "k", "gemini_model": "gemini-3.6-flash"}, {"gemini_api_key": "k"}),
        ({"gemini_api_key": "k", "gemini_model": "gemini-9-pro"}, {"gemini_api_key": "k", "gemini_model": "gemini-9-pro"}),
    ],
    ids=["former-default", "current-default", "chosen"],
)
async def test_migration_drops_a_stored_default_model(
    hass: HomeAssistant, dependencies, stored: dict, expected: dict
) -> None:
    """Older entries stored the default as if chosen, so a new default never reached them."""
    entry = MockConfigEntry(domain=DOMAIN, unique_id=DOMAIN, data={"title": "C"}, options=stored, minor_version=1)
    entry.add_to_hass(hass)
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        assert await hass.config_entries.async_setup(entry.entry_id)
        await hass.async_block_till_done()
    assert dict(entry.options) == expected
    assert entry.minor_version == 2


@pytest.mark.parametrize(
    ("currency", "typed", "stored"),
    [
        ("USD", "https://www.Wine.com/search?q=1", {"lookup_site": "wine.com"}),
        ("USD", "go-upc.com", {}),
        ("CAD", "go-upc.com", {"lookup_site": "go-upc.com"}),
        ("CAD", "saq.com", {}),
        ("CAD", "", {}),
    ],
)
async def test_only_a_chosen_lookup_site_is_stored(
    hass: HomeAssistant, entry, currency: str, typed: str, stored: dict
) -> None:
    hass.config.currency = currency
    result = await _submit_options(hass, entry, {"lookup_site": typed})
    assert result["type"] is FlowResultType.CREATE_ENTRY
    assert entry.options == {"gemini_api_key": "", **stored}
