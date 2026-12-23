"""Label and barcode reading with any AI set up in Home Assistant.

Home Assistant's AI Task entities (OpenAI, Claude, Ollama, Gemini, ...) all
answer the same request, so nothing here depends on which one was chosen.
"""
from __future__ import annotations

import logging
import re
from pathlib import PurePath
from typing import Any, get_args

import voluptuous as vol
from homeassistant.components import ai_task
from homeassistant.core import HomeAssistant
from homeassistant.helpers.selector import (
    NumberSelector,
    NumberSelectorConfig,
    NumberSelectorMode,
    TextSelector,
)
from pydantic import BaseModel, Field

from .const import DOMAIN, OPTION_AI_TASK_ENTITY
from .label_analysis import (
    PROMPT_BARCODE_EXTRACTION,
    BarcodeSchema,
    WineAnalysisSchema,
    async_label_file,
    barcode_lookup_prompt,
    label_prompt,
)
from .websocket_api import _loaded_entry_data, _normalize_label_suggestion

_LOGGER = logging.getLogger(__name__)

# Not every AI can answer null in a structured answer; some then write the word.
_NO_VALUE = {"", "null", "none", "n/a", "unknown"}
PROMPT_NO_VALUE = "Leave a field out, or null, when you do not know its value.\n"

# Which AIs searched the web, and what they found, is not reported by AI Task:
# the page has to be part of the answer.
PROMPT_BARCODE_SOURCE = """
Give the address of the product page you found in 'source_url'.
If you cannot search the web, answer with every field null.
"""


class BarcodeLookupSchema(WineAnalysisSchema):
    source_url: str | None = Field(None, description="Address of the web page where this exact barcode was found.")


def _structure(schema: type[BaseModel]) -> vol.Schema:
    """The answer's shape, as the selectors an AI Task takes."""
    return vol.Schema(
        {
            vol.Optional(name, description=field.description): (
                TextSelector()
                if str in get_args(field.annotation)
                else NumberSelector(
                    NumberSelectorConfig(mode=NumberSelectorMode.BOX, step="any")
                )
            )
            for name, field in schema.model_fields.items()
        }
    )


async def _async_ask(
    hass: HomeAssistant,
    what: str,
    instructions: str,
    schema: type[BaseModel],
    image_path: str | None = None,
) -> dict[str, Any]:
    """Run an AI task on the chosen entity; return its known values.

    Any failure becomes a ValueError, whose message goes to the card (an entity
    that no longer exists, an exhausted quota).
    """
    entry_data = _loaded_entry_data(hass)
    if entry_data is None:
        raise ValueError("Wine Cellar Manager is not loaded.")
    entity_id = entry_data["entry"].options[OPTION_AI_TASK_ENTITY]

    attachments = None
    if image_path:
        # AI Task takes files by media source ID; media_source.py resolves these.
        name = PurePath(await async_label_file(hass, image_path)).name
        attachments = [{"media_content_id": f"media-source://{DOMAIN}/{name}"}]

    try:
        if ai_task.DOMAIN not in hass.config.components:
            raise ValueError(f"{entity_id} is not available.")
        result = await ai_task.async_generate_data(
            hass,
            task_name=f"Wine Cellar Manager {what}",
            entity_id=entity_id,
            instructions=instructions + PROMPT_NO_VALUE,
            structure=_structure(schema),
            attachments=attachments,
        )
        if not isinstance(result.data, dict):
            raise ValueError(f"{entity_id} returned an unexpected answer.")
    except Exception as err:
        _LOGGER.error("%s with %s failed: %r", what.capitalize(), entity_id, err)
        raise ValueError(f"AI Task failed: {err!s}") from err

    return {
        key: value
        for key, value in result.data.items()
        if key in schema.model_fields
        and value is not None
        and str(value).strip().lower() not in _NO_VALUE
    }


async def async_analyze_wine(
    hass: HomeAssistant,
    barcode: str | None = None,
    image_path: str | None = None,
) -> dict[str, Any]:
    """Analyze a wine using its barcode or label image."""
    if barcode and not image_path:
        answer = await _async_ask(
            hass,
            "barcode lookup",
            barcode_lookup_prompt(hass, barcode) + PROMPT_BARCODE_SOURCE,
            BarcodeLookupSchema,
        )
        # Without a page, the answer came from the model's memory, which cannot
        # know what a barcode is: nothing was found.
        source = str(answer.pop("source_url", ""))
        if not answer or not source.lower().startswith(("http://", "https://")):
            return {"suggestion": None, "not_found": True}
        return {"suggestion": _normalize_label_suggestion(answer, "")}

    if not image_path:
        raise ValueError("An image path is required for vision analysis.")
    answer = await _async_ask(
        hass, "label reading", label_prompt(hass), WineAnalysisSchema, image_path
    )
    return {
        "suggestion": _normalize_label_suggestion(answer, image_path),
        "official_image_url": None,
    }


async def async_extract_barcode_from_image(
    hass: HomeAssistant,
    image_path: str,
) -> dict[str, Any]:
    """Read the digits of the barcode in an uploaded photo."""
    answer = await _async_ask(
        hass, "barcode scanning", PROMPT_BARCODE_EXTRACTION, BarcodeSchema, image_path
    )
    # Only the digits: the lookup goes by them, and the card shows them.
    return {"barcode": re.sub(r"\D", "", str(answer.get("barcode") or ""))}
