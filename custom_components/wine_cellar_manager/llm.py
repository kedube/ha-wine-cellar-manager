"""Lets an AI voice assistant look up the bottles (Home Assistant 2026.8 or newer).

Home Assistant imports this file by itself, and only when an assistant asks for
its tools. The tool only reads: nothing said to an assistant removes a bottle.
"""
from __future__ import annotations

from typing import Any

from homeassistant.components.llm import LLMTools
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import llm
from homeassistant.util import dt as dt_util

from .const import DOMAIN, OPTION_VOICE, WINE_TYPES
from .drinking import STAGES, drink_stage, wine_title
from .recommend import available_wines, fold
from .sensor import where_text
from .websocket_api import _loaded_entry_data

try:
    import probatio as vol
except ImportError:  # before Home Assistant 2026.10
    import voluptuous as vol

MAX_RESULTS = 40

PROMPT = (
    "The user keeps a wine cellar in Home Assistant. For any question about their wine, "
    "including what to open or what goes with a meal, call wine_cellar_manager__find_wines "
    "first and only name wines it returns. Prefer wines whose stage is peak, ready or soon "
    "(drink soon) over young ones, follow the user's wishes and their taste, and say where "
    "the bottle is."
)


class FindWinesTool(llm.Tool):
    """Look up the wines in the cellar."""

    name = f"{DOMAIN}__find_wines"
    title = "Find wines"
    description = (
        "List the wines in the user's cellar with their drinking stage, rating, price and "
        "place. Leave the filters out to see all of them, for example to recommend one."
    )
    integration = DOMAIN

    def __init__(self) -> None:
        """Set the parameters."""
        self.parameters = vol.Schema({
            vol.Optional(
                "text", description="Words to find in the name, producer, grape, region, country or notes."
            ): str,
            vol.Optional("wine_type"): vol.In(sorted(WINE_TYPES - {"unset"})),
            vol.Optional("stage", description="soon: its last good year(s); past: too old."): vol.In(
                [stage for stage in STAGES if stage != "none"]
            ),
            vol.Optional("max_price"): vol.Coerce(float),
        })
        if hasattr(llm, "ToolAnnotations"):
            self.annotations = llm.ToolAnnotations(
                read_only=True, destructive=False, idempotent=True, open_world=False
            )

    async def async_call(
        self, hass: HomeAssistant, tool_input: llm.ToolInput, llm_context: llm.LLMContext
    ) -> Any:
        """Look the wines up."""
        args = self.parameters(tool_input.tool_args)
        if (entry_data := _loaded_entry_data(hass)) is None:
            return _result({"error": "The wine cellar is not loaded."}, error=True)
        return _result(find_wines(await entry_data["store"].async_get_cached(), **args))


def find_wines(
    data: dict[str, Any],
    text: str = "",
    wine_type: str = "",
    stage: str = "",
    max_price: float | None = None,
) -> dict[str, Any]:
    """The wines that match, the most urgent first."""
    year = dt_util.now().year
    words = fold(text).split()
    found = []
    for wine in available_wines(data, wine_type=wine_type, max_price=max_price):
        bottle = wine[0]
        known = fold(" ".join(
            str(bottle[key] or "")
            for key in ("wine_name", "producer", "varietal", "region", "country", "vintage", "notes")
        ))
        now = drink_stage(bottle, year)
        if (stage and now != stage) or not all(word in known for word in words):
            continue
        facts = {
            "wine": wine_title(bottle),
            "type": "" if bottle["wine_type"] == "unset" else bottle["wine_type"],
            "grapes": bottle["varietal"],
            "region": ", ".join(filter(None, (bottle["region"], bottle["country"]))),
            "bottles": len(wine),
            "stage": now if now != "none" else "",
            "drink_until": bottle["aging_end_year"],
            "price": bottle["price"],
            "stars_of_5": bottle["rating"],
            "notes": bottle["notes"][:120],
            "where": where_text(data, bottle),
        }
        found.append({key: value for key, value in facts.items() if value not in (None, "")})
    urgency = {"soon": 0, "past": 1, "peak": 2, "ready": 3, None: 4, "young": 5}
    found.sort(key=lambda facts: urgency[facts.get("stage")])
    result: dict[str, Any] = {
        "wines": found[:MAX_RESULTS],
        "different_wines_found": len(found),
        "bottles_found": sum(facts["bottles"] for facts in found),
    }
    if data["taste"]:
        result["user_taste"] = data["taste"]
    return result


def _result(data: dict[str, Any], error: bool = False) -> Any:
    # Before Home Assistant 2026.10, a tool returned its data as it is.
    if hasattr(llm, "ToolResult"):
        return llm.ToolResult(data=data, error=error)
    return data


@callback
def async_get_tools(
    hass: HomeAssistant, llm_context: llm.LLMContext, api_id: str
) -> LLMTools | None:
    """The tools for an assistant, when the owner turned that on in the options."""
    entry_data = _loaded_entry_data(hass)
    if (
        api_id != llm.LLM_API_ASSIST
        or entry_data is None
        or not entry_data["entry"].options.get(OPTION_VOICE)
    ):
        return None
    return LLMTools(tools=[FindWinesTool()], prompt=PROMPT)
