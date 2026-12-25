"""The sensors, calendar, to-do list, voice tool, actions and messages."""
from __future__ import annotations

from datetime import timedelta
from pathlib import Path
from typing import Any
from unittest.mock import patch

import pytest
import yaml
from homeassistant.core import Context, HomeAssistant
from homeassistant.data_entry_flow import FlowResultType
from homeassistant.exceptions import ServiceValidationError, Unauthorized
from homeassistant.helpers import device_registry as dr
from homeassistant.helpers import entity_registry as er
from homeassistant.util import dt as dt_util

from custom_components.wine_cellar_manager.transfer import export_csv

from .common import DOMAIN, add_cellar, open_options, save_bottle

try:
    from pytest_homeassistant.common import async_fire_time_changed, async_mock_service
except ImportError:
    from pytest_homeassistant_custom_component.common import (
        async_fire_time_changed,
        async_mock_service,
    )

YEAR = dt_util.now().year
SHELVES = [{"id": "s1", "name": "Reds", "capacity_front": 6}]


def state(hass: HomeAssistant, entry, platform: str, key: str, cellar: str = ""):
    """The state of an entity, by what it is about."""
    unique_id = "_".join(filter(None, (entry.entry_id, cellar, key)))
    entity_id = er.async_get(hass).async_get_entity_id(platform, DOMAIN, unique_id)
    return hass.states.get(entity_id) if entity_id else None


async def cellar_with_wines(ws) -> str:
    """A cellar with wines at different stages."""
    cellar = await add_cellar(ws)
    await ws(type="save_cellar", cellar_id=cellar, name="Kitchen", shelves=SHELVES)
    for position, (name, start, end) in enumerate(
        [("Young", 1, 9), ("Ready", -1, 9), ("Soon", -3, 0), ("Soon", -3, 0), ("Past", -9, -1)], start=1
    ):
        await save_bottle(ws, cellar, position, wine_name=name, price=10, wine_type="red",
                          aging_start_year=YEAR + start, aging_end_year=YEAR + end)
    await ws(type="save_bottle", wine_name="Elsewhere", price=5, place_note="Garage", wine_type="white")
    await ws(type="save_bottle", wine_name="On its way", price=99, place="ordered", expected_at=f"{YEAR + 1}-03-04")
    return cellar


async def test_sensors(hass: HomeAssistant, entry, ws) -> None:
    cellar = await cellar_with_wines(ws)
    await hass.async_block_till_done()
    values = {key: state(hass, entry, "sensor", key).state for key in (
        "wine_stock_status", "total_cellar_capacity", "ready_to_drink", "drink_soon", "past_window",
        "too_young", "bottles_elsewhere", "drunk_this_year")}
    assert values == {
        "wine_stock_status": "5", "total_cellar_capacity": "6", "ready_to_drink": "3", "drink_soon": "2",
        "past_window": "1", "too_young": "1", "bottles_elsewhere": "2", "drunk_this_year": "0"}
    # What is still to be delivered is worth nothing yet.
    value = state(hass, entry, "sensor", "cellar_value")
    assert (float(value.state), value.attributes["unit_of_measurement"]) == (55, hass.config.currency)
    assert state(hass, entry, "sensor", "drink_soon").attributes["wines"] == [
        {"wine": "Soon", "bottles": 2, "until": YEAR, "where": "Kitchen, Reds"}]
    assert (state(hass, entry, "sensor", "bottles", cellar).state, state(hass, entry, "sensor", "free_slots", cellar).state) == ("5", "1")

    bottle = (await ws(type="data"))["bottles"][0]["id"]
    await ws(type="consume_bottle", bottle_id=bottle)
    other = (await ws(type="data"))["bottles"][0]["id"]
    await ws(type="consume_bottle", bottle_id=other, reason="broken")
    await hass.async_block_till_done()
    assert state(hass, entry, "sensor", "drunk_this_year").state == "1"


async def test_cellar_devices_follow_the_cellars(hass: HomeAssistant, entry, ws) -> None:
    cellar = await add_cellar(ws)
    await hass.async_block_till_done()
    registry = dr.async_get(hass)
    devices = {
        next(iter(device.identifiers))[1]: device
        for device in dr.async_entries_for_config_entry(registry, entry.entry_id)
    }
    device = devices[f"{entry.entry_id}_{cellar}"]
    hub = devices[entry.entry_id]
    assert (device.name, device.via_device_id) == ("C", hub.id)
    await ws(type="save_cellar", cellar_id=cellar, name="Renamed", shelves=SHELVES)
    await hass.async_block_till_done()
    assert registry.async_get(device.id).name == "Renamed"
    await ws(type="delete_cellar", cellar_id=cellar)
    await hass.async_block_till_done()
    assert registry.async_get(device.id) is None
    assert state(hass, entry, "sensor", "bottles", cellar) is None
    assert registry.async_get(hub.id)


async def test_climate_problem(hass: HomeAssistant, entry, ws) -> None:
    cellar = await add_cellar(ws)
    await hass.async_block_till_done()
    assert state(hass, entry, "binary_sensor", "climate_problem", cellar) is None
    hass.states.async_set("sensor.t", "55", {"unit_of_measurement": "°F"})
    hass.states.async_set("sensor.h", "unavailable")
    climate = {"temperature_entity": "sensor.t", "humidity_entity": "sensor.h"}
    await ws(type="save_cellar", cellar_id=cellar, name="C", shelves=SHELVES, climate=climate)
    await hass.async_block_till_done()

    def problem():
        found = state(hass, entry, "binary_sensor", "climate_problem", cellar)
        return found.state, found.attributes.get("problems")

    assert problem() == ("off", [])
    hass.states.async_set("sensor.t", "70", {"unit_of_measurement": "°F"})
    hass.states.async_set("sensor.h", "30")
    await hass.async_block_till_done()
    assert problem() == ("on", ["too_warm", "too_dry"])
    await ws(type="save_cellar", cellar_id=cellar, name="C", shelves=SHELVES, climate={**climate, "temperature_max": 22, "humidity_min": 20})
    await hass.async_block_till_done()
    assert problem() == ("off", [])
    hass.states.async_set("sensor.t", "unknown")
    hass.states.async_set("sensor.h", "unknown")
    await hass.async_block_till_done()
    assert problem()[0] == "unavailable"


async def test_calendar(hass: HomeAssistant, entry, ws) -> None:
    await cellar_with_wines(ws)
    await hass.async_block_till_done()
    entity_id = state(hass, entry, "calendar", "drinking_windows").entity_id
    answer = await hass.services.async_call("calendar", "get_events", {
        "entity_id": entity_id, "start_date_time": f"{YEAR}-01-01 00:00:00", "end_date_time": f"{YEAR + 2}-01-01 00:00:00",
    }, blocking=True, return_response=True)
    assert [(e["start"], e["summary"]) for e in answer[entity_id]["events"]] == [
        (f"{YEAR}-01-01", "Last good year: Soon (×2)"),
        (f"{YEAR + 1}-01-01", "Ready to drink: Young"),
        (f"{YEAR + 1}-03-04", "Delivery: On its way"),
    ]
    assert answer[entity_id]["events"][0]["location"] == "Kitchen, Reds"


async def test_wish_list_is_a_todo_list(hass: HomeAssistant, entry, ws) -> None:
    wish = (await ws(type="save_wish", wine_name="Barolo", producer="Vietti", vintage=2019, quantity=2))["wish_id"]
    await hass.async_block_till_done()
    entity_id = state(hass, entry, "todo", "wish_list").entity_id

    async def call(action, **data):
        return await hass.services.async_call(
            "todo", action, {"entity_id": entity_id, **data}, blocking=True, return_response=action == "get_items")

    async def items():
        return [(i["summary"], i["status"]) for i in (await call("get_items", status=["needs_action", "completed"]))[entity_id]["items"]]

    await call("add_item", item="Something red", description="cheap")
    assert await items() == [("Vietti Barolo 2019 (×2)", "needs_action"), ("Something red", "needs_action")]
    await call("update_item", item=wish, status="completed")
    stored = (await ws(type="data"))["wishlist"][0]
    # Ticking it off keeps its details.
    assert (stored["done"], stored["producer"], stored["quantity"]) == (True, "Vietti", 2)
    await call("update_item", item=wish, rename="Barbera")
    stored = (await ws(type="data"))["wishlist"][0]
    assert (stored["wine_name"], stored["producer"], stored["vintage"], stored["quantity"], stored["done"]) == ("Barbera", "", None, 1, True)
    await call("remove_item", item=[wish])
    assert await items() == [("Something red", "needs_action")]


async def test_actions(hass: HomeAssistant, entry, ws) -> None:
    await ws(type="save_cellar", name="Kitchen", shelves=SHELVES)

    async def call(action, response=False, **data):
        return await hass.services.async_call(DOMAIN, action, data, blocking=True, return_response=response)

    added = await call("add_bottle", True, wine_name="Barolo", vintage=2019, cellar="kitchen", quantity=2, purchased_at="2026-05-06")
    assert len(added["bottle_ids"]) == 2
    await call("add_bottle", wine_name="Loose", place_note="Garage")
    with pytest.raises(ServiceValidationError, match="There are not enough free slots") as err:
        await call("add_bottle", wine_name="X", cellar="Kitchen", quantity=5)
    # Home Assistant shows it in the user's language.
    assert (err.value.translation_domain, err.value.translation_key) == (DOMAIN, "not_enough_slots")
    with pytest.raises(ServiceValidationError):
        await call("add_bottle", wine_name="X", cellar="Nowhere")
    found = await call("get_bottles", True, text="barolo 2019")
    assert (found["count"], found["bottles"][0]["title"], found["bottles"][0]["where"], found["bottles"][0]["purchased_at"]) == (
        2, "Barolo 2019", "Kitchen, Reds", "2026-05-06")
    loose = (await call("get_bottles", True, text="loose"))["bottles"][0]
    assert loose["where"] == "Garage"
    await call("move_bottle", bottle_id=loose["id"], cellar="Kitchen")
    assert (await call("get_bottles", True, cellar="Kitchen"))["count"] == 3
    await call("consume_bottle", bottle_id=added["bottle_ids"][0], rating=4.5, tasting_note="Good", occasion="Lunch")
    (drunk,) = (await ws(type="data"))["consumed_bottles"]
    assert (drunk["rating"], drunk["tasting_note"], drunk["occasion"], drunk["consumed_reason"]) == (4.5, "Good", "Lunch", "drank")
    for action, data, key in (
        ("consume_bottle", {"bottle_id": "x"}, "no_such_bottle"),
        ("move_bottle", {"bottle_id": "x"}, "no_such_bottle"),
        ("add_bottle", {"wine_name": " "}, "no_wine_name"),
        ("add_bottle", {"wine_name": "X", "aging_start_year": 2030, "aging_end_year": 2020}, "years_order"),
    ):
        with pytest.raises(ServiceValidationError) as err:
            await call(action, **data)
        assert err.value.translation_key == key


@pytest.mark.parametrize("typed", ["rose", "rosé"])
async def test_actions_take_rose_with_or_without_its_accent(hass: HomeAssistant, ws, typed: str) -> None:
    async def call(name: str, answer: bool = False, **data: Any) -> Any:
        return await hass.services.async_call(DOMAIN, name, data, blocking=True, return_response=answer)

    await call("add_bottle", wine_name="Tavel", wine_type=typed)
    await call("add_bottle", wine_name="Chablis", wine_type="white")
    found = await call("get_bottles", True, wine_type=typed)
    assert [(b["wine_name"], b["wine_type"]) for b in found["bottles"]] == [("Tavel", "rosé")]
    assert (await call("recommend", True, wine_type=typed))["picks"][0]["title"] == "Tavel"


async def test_every_action_field_is_described(hass: HomeAssistant, entry) -> None:
    path = Path(hass.config.path("custom_components", DOMAIN, "services.yaml"))
    if not path.exists():
        path = Path(__file__).parent.parent / "custom_components" / DOMAIN / "services.yaml"
    actions = {name: action or {} for name, action in yaml.safe_load(path.read_text()).items()}
    assert set(actions) == {"rebuild_ready", "add_bottle", "consume_bottle", "move_bottle", "get_bottles", "recommend"}
    schemas = hass.services.async_services()[DOMAIN]
    for name, action in actions.items():
        accepted = {str(key) for key in schemas[name].schema.schema} if schemas[name].schema else set()
        assert set(action.get("fields", {})) == accepted, name


async def test_voice_tool(hass: HomeAssistant, entry, ws) -> None:
    llm_component = pytest.importorskip("homeassistant.components.llm")
    from homeassistant.core import Context
    from homeassistant.helpers import llm

    from custom_components.wine_cellar_manager import llm as tools

    assert llm_component
    await cellar_with_wines(ws)
    await ws(type="save_taste", taste="Bold reds")
    context = llm.LLMContext(platform="test", context=Context(), language="en", assistant="conversation", device_id=None)
    # Off until the owner allows it.
    assert tools.async_get_tools(hass, context, "assist") is None
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        hass.config_entries.async_update_entry(entry, options={**entry.options, "voice_lookup": True})
        await hass.async_block_till_done()
    assert tools.async_get_tools(hass, context, "other") is None
    offered = tools.async_get_tools(hass, context, "assist")
    (tool,) = offered.tools
    assert tool.name in offered.prompt

    async def ask(**args):
        result = await tool.async_call(hass, llm.ToolInput(tool_name=tool.name, tool_args=args), context)
        return getattr(result, "data", result)

    everything = await ask()
    assert [w["wine"] for w in everything["wines"]] == ["Soon", "Past", "Ready", "Elsewhere", "Young"]
    assert (everything["bottles_found"], everything["user_taste"]) == (6, "Bold reds")
    assert everything["wines"][0] == {"wine": "Soon", "type": "red", "bottles": 2, "stage": "soon", "drink_until": YEAR, "price": 10.0, "where": "Kitchen, Reds"}
    assert [w["wine"] for w in (await ask(wine_type="white", max_price=6))["wines"]] == ["Elsewhere"]
    assert (await ask(text="nothing like it"))["wines"] == []


async def _options(hass, entry, **options) -> None:
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        hass.config_entries.async_update_entry(entry, options={**entry.options, **options})
        await hass.async_block_till_done()


async def test_message_options(hass: HomeAssistant, entry) -> None:
    async_mock_service(hass, "notify", "mobile_app_phone")
    form = await open_options(hass, entry, "messages")
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        result = await hass.config_entries.options.async_configure(
            form["flow_id"], {"reminder": "monthly", "climate_alerts": True, "notify": ["notify.mobile_app_phone"]})
        await hass.async_block_till_done()
    assert result["type"] is FlowResultType.CREATE_ENTRY
    # The options of the other form stay.
    assert entry.options == {"gemini_api_key": "", "reminder": "monthly", "climate_alerts": True, "notify": ["notify.mobile_app_phone"]}
    form = await open_options(hass, entry, "ai")
    with patch("custom_components.wine_cellar_manager.add_extra_js_url"):
        await hass.config_entries.options.async_configure(form["flow_id"], {"gemini_api_key": "k"})
        await hass.async_block_till_done()
    assert (entry.options["gemini_api_key"], entry.options["reminder"]) == ("k", "monthly")


async def test_reminder_is_sent_once_a_month(hass: HomeAssistant, entry, ws, freezer) -> None:
    messages = async_mock_service(hass, "notify", "phone")
    await cellar_with_wines(ws)
    # A day of this year, so that the stages stay as they are.
    start = dt_util.now().replace(month=11, day=3, hour=9, minute=0, second=0, microsecond=0)
    freezer.move_to(start)
    await _options(hass, entry, reminder="monthly", notify=["notify.phone"])

    async def at(when) -> None:
        freezer.move_to(when)
        async_fire_time_changed(hass, when)
        await hass.async_block_till_done(wait_background_tasks=True)

    assert messages == []
    await at(start.replace(hour=10))
    assert len(messages) == 1
    assert messages[0].data["title"] == "Wine to drink soon"
    assert messages[0].data["message"] == "Drink soon: Soon (×2)\nPast their window: Past"
    await at(start.replace(hour=10) + timedelta(days=1))
    assert len(messages) == 1
    await at(start.replace(month=12, day=2, hour=10))
    assert len(messages) == 2


async def test_climate_alert_after_half_an_hour(hass: HomeAssistant, entry, ws, freezer) -> None:
    created = async_mock_service(hass, "persistent_notification", "create")
    hass.states.async_set("sensor.t", "25", {"unit_of_measurement": "°C"})
    await ws(type="save_cellar", name="Kitchen", shelves=SHELVES, climate={"temperature_entity": "sensor.t"})
    # A notify action that no longer exists: the message is shown instead.
    await _options(hass, entry, climate_alerts=True, notify=["notify.gone"])
    now = dt_util.utcnow()

    async def wait(minutes: int) -> None:
        nonlocal now
        for _ in range(minutes // 5):
            now += timedelta(minutes=5, seconds=1)
            freezer.move_to(now)
            async_fire_time_changed(hass, now)
            await hass.async_block_till_done(wait_background_tasks=True)

    await wait(20)
    assert created == []
    await wait(20)
    assert [c.data["message"] for c in created] == ["Kitchen is too warm for wine: 25.0 °C."]
    # Told once, until it was right again.
    await wait(60)
    assert len(created) == 1
    hass.states.async_set("sensor.t", "12", {"unit_of_measurement": "°C"})
    await wait(5)
    hass.states.async_set("sensor.t", "4", {"unit_of_measurement": "°C"})
    await wait(40)
    assert created[-1].data["message"] == "Kitchen is too cold for wine: 4.0 °C."


async def test_export_can_be_downloaded_and_read_back(hass: HomeAssistant, entry, ws, hass_client, hass_client_no_auth) -> None:
    await cellar_with_wines(ws)
    await ws(type="save_wish", wine_name="Wanted", notes="=1+1")
    client = await hass_client()
    answer = await client.get("/api/wine_cellar_manager/export.csv")
    assert answer.status == 200
    assert "attachment" in answer.headers["Content-Disposition"]
    text = await answer.text()
    assert "'=1+1" in text
    assert (await (await hass_client_no_auth()).get("/api/wine_cellar_manager/export.csv")).status == 401
    # Everything in it is still here.
    preview = await ws(type="import", text=text, preview=True)
    assert (preview["format"], preview["already_here"], sum(preview["counts"].values())) == ("own", 8, 0)
    # On another Home Assistant, it is all new.
    for bottle in (await ws(type="data"))["bottles"]:
        await ws(type="delete_bottle", bottle_id=bottle["id"])
    cellar = (await ws(type="data"))["cellars"][0]["id"]
    assert await ws(type="import", text=text, cellar_id=cellar) == {
        "bottles": 5, "loose_bottles": 0, "consumed_bottles": 0, "wishlist": 0}
    assert sorted(b["position"] for b in (await ws(type="data"))["bottles"]) == [1, 2, 3, 4, 5]


async def test_read_only_users_change_nothing_with_actions(
    hass: HomeAssistant, entry, ws, hass_read_only_user
) -> None:
    cellar = await cellar_with_wines(ws)
    before = await ws(type="data")
    context = Context(user_id=hass_read_only_user.id)
    bottle_id = before["bottles"][0]["id"]
    for action, data in (
        ("add_bottle", {"wine_name": "X"}),
        ("consume_bottle", {"bottle_id": bottle_id}),
        ("move_bottle", {"bottle_id": [bottle_id]}),
    ):
        with pytest.raises(Unauthorized):
            await hass.services.async_call(DOMAIN, action, data, blocking=True, context=context)
    after = await ws(type="data")
    assert (after["bottles"], after["loose_bottles"]) == (before["bottles"], before["loose_bottles"])
    # They may look, and get suggestions that do not use the owner's AI.
    found = await hass.services.async_call(DOMAIN, "get_bottles", {}, blocking=True, return_response=True, context=context)
    assert found["count"]
    with patch("custom_components.wine_cellar_manager.services.async_recommending_ai", side_effect=AssertionError):
        answer = await hass.services.async_call(
            DOMAIN, "recommend", {"criteria": "red"}, blocking=True, return_response=True, context=context)
    assert answer["source"] == "rules" and cellar


async def test_climate_alert_with_a_sensor_that_drops_out(hass: HomeAssistant, entry, ws, freezer) -> None:
    created = async_mock_service(hass, "persistent_notification", "create")
    hass.states.async_set("sensor.t", "12", {"unit_of_measurement": "°C"})
    hass.states.async_set("sensor.h", "95")
    cellar = await add_cellar(ws)
    await ws(type="save_cellar", cellar_id=cellar, name="C", shelves=SHELVES, climate={"temperature_entity": "sensor.t", "humidity_entity": "sensor.h"})
    await _options(hass, entry, climate_alerts=True)
    now = dt_util.utcnow()
    for step in range(60):  # five hours, silent for a moment every 25 minutes
        hass.states.async_set("sensor.h", "unavailable" if step % 5 == 4 else "95")
        now += timedelta(minutes=5, seconds=1)
        freezer.move_to(now)
        async_fire_time_changed(hass, now)
        await hass.async_block_till_done(wait_background_tasks=True)
    assert len(created) == 1


async def test_a_cellar_gets_its_sensor_back(hass: HomeAssistant, entry, ws, caplog) -> None:
    hass.states.async_set("sensor.t", "12", {"unit_of_measurement": "°C"})
    cellar = await add_cellar(ws)
    for sensor, shown in (("sensor.t", "off"), ("", "unavailable"), ("sensor.t", "off")):
        await ws(type="save_cellar", cellar_id=cellar, name="C", shelves=SHELVES, climate={"temperature_entity": sensor})
        await hass.async_block_till_done()
        assert state(hass, entry, "binary_sensor", "climate_problem", cellar).state == shown
    assert "unique ID" not in caplog.text


async def test_an_unreadable_day_does_not_break_the_sensor(hass: HomeAssistant, entry, ws) -> None:
    store = hass.data[DOMAIN][entry.entry_id]["store"]
    data = await store.async_get_cached()
    await store.async_save({**data, "consumed_bottles": [
        {"wine_name": "A", "consumed_at": "yesterday"}, {"wine_name": "B", "consumed_at": dt_util.utcnow().isoformat()},
    ]})
    await hass.async_block_till_done()
    assert state(hass, entry, "sensor", "drunk_this_year").state == "1"


async def test_export_gives_the_local_day(hass: HomeAssistant) -> None:
    await hass.config.async_set_time_zone("America/New_York")
    bottle = {"wine_type": "red", "wine_name": "A", "consumed_at": "2026-05-02T01:00:00+00:00", "created_at": "2026-01-01T03:00:00+00:00"}
    text = export_csv({"cellars": [], "bottles": [], "loose_bottles": [], "consumed_bottles": [bottle], "wishlist": []}, "CAD")
    assert "2026-05-01" in text and "2025-12-31" in text
