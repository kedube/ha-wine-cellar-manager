"""What to open: the pairing rules, and what is asked of the AI."""
from __future__ import annotations

from unittest.mock import AsyncMock, patch

import pytest
from homeassistant.core import HomeAssistant
from homeassistant.util import dt as dt_util

from custom_components.wine_cellar_manager.recommend import picks_from_answer

from .common import DOMAIN, add_cellar, save_bottle

YEAR = dt_util.now().year
VISION = "custom_components.wine_cellar_manager.gemini_vision.async_recommend"


@pytest.fixture
async def cellar(ws) -> str:
    """A cellar with a few wines."""
    cellar = await add_cellar(ws)
    window = {"aging_start_year": YEAR - 1, "aging_end_year": YEAR + 5}
    for position, wine in enumerate([
        {"wine_name": "Barolo", "wine_type": "red", "varietal": "Nebbiolo", "price": 60, "notes": "Rose, tar", "rating": 4.5},
        {"wine_name": "Chablis", "wine_type": "white", "varietal": "Chardonnay", "price": 25},
        {"wine_name": "Chablis", "wine_type": "white", "varietal": "Chardonnay", "price": 25},
        {"wine_name": "Bordeaux", "wine_type": "red", "price": 20, "aging_start_year": YEAR + 3},
        {"wine_name": "Sauternes", "wine_type": "sweet"},
    ], start=1):
        await save_bottle(ws, cellar, position, **{**window, **wine})
    await ws(type="save_bottle", wine_name="Ordered Muscadet", wine_type="white", place="ordered", **window)
    return cellar


async def recommend(ws, **msg):
    result = await ws(type="recommend", **msg)
    return result, [pick["title"] for pick in result["picks"]]


async def test_rules(ws, cellar) -> None:
    result, titles = await recommend(ws, meal="fish")
    # Not the one still to be delivered, and nothing that does not go with fish.
    assert (result["source"], titles) == ("rules", ["Chablis"])
    assert len(result["picks"][0]["bottle_ids"]) == 2
    assert (await recommend(ws, meal="red_meat"))[1] == ["Barolo"]  # the Bordeaux is too young
    assert (await recommend(ws, meal="dessert"))[1] == ["Sauternes"]
    assert (await recommend(ws, max_price=30))[1] == ["Chablis"]
    assert (await recommend(ws, meal="seafood", cellar_id="other"))[1] == []


async def test_ai_reads_the_criteria(hass: HomeAssistant, entry, ws, cellar) -> None:
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        hass.config_entries.async_update_entry(entry, options={"gemini_api_key": "k"})
        await hass.async_block_till_done()
    await ws(type="save_taste", taste="No oak, please")
    bottle = (await ws(type="data"))["bottles"][0]["id"]
    await ws(type="consume_bottle", bottle_id=bottle)
    await ws(type="restore_consumed_bottle", consumed_id=(await ws(type="data"))["consumed_bottles"][0]["id"])

    def answer(_hass, prompt):
        lines = [line for line in prompt.splitlines() if line.startswith('{"ref"')]
        ref = next(i for i, line in enumerate(lines, start=1) if "Barolo" in line)
        return {"pick_1": ref, "reason_1": "Elegant enough.", "pick_2": 99, "pick_3": ref, "summary": "Open it an hour before."}

    with patch(VISION, AsyncMock(side_effect=answer)) as asked:
        result, titles = await recommend(ws, criteria='Something for "six friends"', language="fr")
    assert (result["source"], titles, result["picks"][0]["reason"], result["summary"]) == (
        "ai", ["Barolo"], "Elegant enough.", "Open it an hour before.")
    prompt = asked.call_args.args[1]
    assert '\\"six friends\\"' in prompt
    assert "No oak, please" in prompt
    assert "language: fr" in prompt
    assert '"notes": "Rose, tar"' in prompt
    assert '"bottles": 2' in prompt
    assert "Muscadet" not in prompt

    # A failure is told, and the rules answer.
    with patch(VISION, AsyncMock(side_effect=ValueError("quota"))):
        result, titles = await recommend(ws, criteria="x", meal="fish")
    assert (result["source"], result["error"], titles) == ("rules", "quota", ["Chablis"])


async def test_ai_is_not_asked_without_wishes(hass: HomeAssistant, entry, ws, cellar) -> None:
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        hass.config_entries.async_update_entry(entry, options={"gemini_api_key": "k"})
        await hass.async_block_till_done()
    with patch(VISION, AsyncMock()) as asked:
        assert (await recommend(ws, meal="fish"))[0]["source"] == "rules"
        asked.assert_not_called()


async def test_the_action_answers_with_the_bottles(hass: HomeAssistant, cellar) -> None:
    answer = await hass.services.async_call(
        DOMAIN, "recommend", {"meal": "fish", "count": 1}, blocking=True, return_response=True)
    (pick,) = answer["picks"]
    assert (pick["title"], pick["where"], pick["price"], pick["stage"]) == ("Chablis", "C, Shelf 1", 25, "ready")


async def test_read_only_user_gets_the_rules(hass: HomeAssistant, entry, ws, cellar, hass_ws_client, hass_read_only_access_token) -> None:
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        hass.config_entries.async_update_entry(entry, options={"gemini_api_key": "k"})
        await hass.async_block_till_done()
    client = await hass_ws_client(hass, hass_read_only_access_token)
    with patch(VISION, AsyncMock()) as asked:
        await client.send_json_auto_id({"type": f"{DOMAIN}/recommend", "criteria": "anything"})
        reply = await client.receive_json()
        assert reply["success"] and reply["result"]["source"] == "rules"
        asked.assert_not_called()


def test_unusable_numbers_are_dropped() -> None:
    assert picks_from_answer({"pick_1": "none", "pick_2": -1, "pick_3": 1.0}, []) == []
