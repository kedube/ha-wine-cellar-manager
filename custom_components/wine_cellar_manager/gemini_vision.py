"""Gemini Vision AI Engine for Wine Cellar Manager using google-genai."""
from __future__ import annotations

import json
import logging
import re
from typing import Any

from homeassistant.core import HomeAssistant

from .const import DEFAULT_GEMINI_MODEL, OPTION_GEMINI_API_KEY, OPTION_GEMINI_MODEL
from .label_analysis import (
    PROMPT_BARCODE_EXTRACTION,
    PROMPT_LABEL_FRAME,
    BarcodeSchema,
    LabelFrameSchema,
    PicturePagesSchema,
    RecommendationSchema,
    WineAnalysisSchema,
    WineDetailsSchema,
    WineSchema,
    async_label_file,
    barcode_lookup_prompt,
    label_prompt,
    picture_pages_prompt,
    web_pages,
    wine_details_answer,
    wine_details_prompt,
)
from .storage import _detect_image_mime
from .websocket_api import _label_frame, _loaded_entry_data, _normalize_label_suggestion

_LOGGER = logging.getLogger(__name__)

# Reading a label takes a few seconds. Without a limit the SDK waits forever
# on a stalled request, holding an executor thread.
GEMINI_TIMEOUT_MS = 60_000

# Looking up a wine runs with Google Search. Grounding cannot be combined with
# a response schema on every model, so the JSON is asked for in the prompt.
PROMPT_JSON_ANSWER = """
Answer with one JSON object and nothing else, with these keys (null when unknown): {keys}
"""


def _make_client(api_key: str) -> Any:
    """Create a Gemini client. It loads certificates, so it runs in the executor."""
    from google import genai
    from google.genai import types

    return genai.Client(
        api_key=api_key, http_options=types.HttpOptions(timeout=GEMINI_TIMEOUT_MS)
    )


async def _async_get_client_and_model(hass: HomeAssistant) -> tuple[Any, str]:
    """Return the loaded entry's Gemini client and model name.

    The options are read here, in the event loop. The client is made once per
    loaded entry and closed when it unloads; changing the options reloads the
    entry, so the key never changes under a client.
    """
    entry_data = _loaded_entry_data(hass)
    if entry_data is None:
        raise ValueError("Wine Cellar Manager is not loaded.")
    options = entry_data["entry"].options
    api_key = options.get(OPTION_GEMINI_API_KEY, "")
    # No model in the options means the current default (see const.py).
    model_name = options.get(OPTION_GEMINI_MODEL) or DEFAULT_GEMINI_MODEL
    if not api_key:
        raise ValueError("No AI is chosen in the integration options, and no Gemini API key is set.")

    client = entry_data.get("gemini_client")
    if client is None:
        new_client = await hass.async_add_executor_job(_make_client, api_key)
        # Two first requests at once each made one: keep one, close the other.
        client = entry_data.setdefault("gemini_client", new_client)
        if client is not new_client:
            await hass.async_add_executor_job(new_client.close)
    return client, model_name


def _load_image_bytes_and_mime(local_path: str) -> tuple[bytes, str]:
    """Read a label image and detect its MIME type from its magic bytes."""
    with open(local_path, "rb") as f:
        data = f.read()
    return data, _detect_image_mime(data) or "image/jpeg"


def _image_part(local_path: str) -> Any:
    """Return a label image as a Gemini content part (executor: reads the file)."""
    from google.genai import types

    image_bytes, mime_type = _load_image_bytes_and_mime(local_path)
    return types.Part.from_bytes(data=image_bytes, mime_type=mime_type)


def _generate(client: Any, model_name: str, contents: Any, schema: Any) -> dict[str, Any]:
    """Ask Gemini for a JSON answer in the given schema (executor: blocking I/O)."""
    from google.genai import types

    response = client.models.generate_content(
        model=model_name,
        contents=contents,
        config=types.GenerateContentConfig(
            response_mime_type="application/json",
            response_schema=schema,
        ),
    )
    text = getattr(response, "text", None)
    if not text:
        # No candidates: the request was blocked, or the model said nothing.
        raise ValueError("Gemini returned no answer.")
    answer = json.loads(text)
    if not isinstance(answer, dict):
        raise ValueError("Gemini returned an unexpected answer.")
    return answer


def _json_object(text: str) -> dict[str, Any]:
    """The JSON object in a free-text answer (it may sit in a ```json block)."""
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end < start:
        raise ValueError("Gemini returned an unexpected answer.")
    answer = json.loads(text[start : end + 1])
    if not isinstance(answer, dict):
        raise ValueError("Gemini returned an unexpected answer.")
    return answer


def _generate_grounded(
    client: Any, model_name: str, contents: Any, schema: Any
) -> tuple[dict[str, Any], list[str]]:
    """Ask Gemini with Google Search (executor: blocking I/O).

    Returns the answer, empty when it holds none, and the addresses of the web
    pages it cites: without any, it came from the model's memory.
    """
    from google.genai import types

    response = client.models.generate_content(
        model=model_name,
        contents=contents,
        config=types.GenerateContentConfig(
            tools=[types.Tool(google_search=types.GoogleSearch())],
        ),
    )
    text = getattr(response, "text", None)
    if not text:
        raise ValueError("Gemini returned no answer.")
    candidates = getattr(response, "candidates", None) or []
    metadata = getattr(candidates[0], "grounding_metadata", None) if candidates else None
    chunks = (getattr(metadata, "grounding_chunks", None) if metadata else None) or []
    sources = [getattr(getattr(chunk, "web", None), "uri", None) or "" for chunk in chunks]
    try:
        answer = _json_object(text)
    except ValueError:
        # Prose instead of the JSON ("I could not find this barcode").
        return {}, sources
    # No schema holds the answer to its shape: a blend can come as a list.
    return {
        key: ", ".join(map(str, value)) if isinstance(value, list) else value
        for key in schema.model_fields
        if (value := answer.get(key)) not in (None, "", [])
    }, sources


async def _async_ask(hass: HomeAssistant, what: str, job: Any) -> Any:
    """Run a Gemini request in the executor.

    Any failure becomes a ValueError, whose message the card shows (an invalid
    key, an exhausted quota).
    """
    try:
        return await hass.async_add_executor_job(job)
    except Exception as err:
        message = str(err)
        # Google quotes the key in some errors ("Consumer 'api_key:...' has been suspended").
        entry_data = _loaded_entry_data(hass)
        if entry_data and (key := entry_data["entry"].options.get(OPTION_GEMINI_API_KEY)):
            message = message.replace(key, "***")
        _LOGGER.error("Gemini %s failed: %s: %s", what, type(err).__name__, message)
        raise ValueError(f"Gemini API call failed: {message}") from None


async def async_analyze_wine(
    hass: HomeAssistant,
    barcode: str | None = None,
    image_path: str | None = None,
    language: str = "",
) -> dict[str, Any]:
    """Analyze a wine using its barcode or label image via Gemini Vision."""
    client, model_name = await _async_get_client_and_model(hass)
    prompt = label_prompt(hass, language)

    if barcode and not image_path:
        contents = barcode_lookup_prompt(hass, barcode, language) + PROMPT_JSON_ANSWER.format(
            keys=", ".join(WineSchema.model_fields)
        )
        suggestion_raw, sources = await _async_ask(
            hass,
            "barcode lookup",
            lambda: _generate_grounded(client, model_name, contents, WineSchema),
        )
        if not suggestion_raw or not sources:
            # The model's memory cannot know what a barcode is. The card says
            # no wine was found for it.
            return {"suggestion": None, "not_found": True}
        return {"suggestion": _normalize_label_suggestion(suggestion_raw, "")}

    if not image_path:
        raise ValueError("An image path is required for vision analysis.")
    local_path = await async_label_file(hass, image_path)

    raw_json = await _async_ask(
        hass,
        "vision generation",
        lambda: _generate(
            client, model_name, [_image_part(local_path), prompt], WineAnalysisSchema
        ),
    )
    return {
        "suggestion": _normalize_label_suggestion(raw_json, image_path),
        "label_frame": _label_frame(raw_json),
        "official_image_url": None,
    }


async def async_complete_wine(
    hass: HomeAssistant, wine: dict[str, Any], language: str = ""
) -> dict[str, Any]:
    """Find out what is missing about a bottle typed in by hand."""
    client, model_name = await _async_get_client_and_model(hass)
    # Without a schema, the keys' descriptions go into the prompt.
    contents = wine_details_prompt(hass, wine, language) + PROMPT_JSON_ANSWER.format(
        keys="".join(
            f"\n- {name}: {field.description}"
            for name, field in WineDetailsSchema.model_fields.items()
        )
    )
    answer, sources = await _async_ask(
        hass,
        "wine lookup",
        lambda: _generate_grounded(client, model_name, contents, WineDetailsSchema),
    )
    return wine_details_answer(wine, answer, bool(sources))


async def async_frame_label(hass: HomeAssistant, image_path: str) -> dict[str, Any] | None:
    """How to turn and crop a label photo; None when there is nothing to do."""
    local_path = await async_label_file(hass, image_path)
    client, model_name = await _async_get_client_and_model(hass)
    answer = await _async_ask(
        hass,
        "label search",
        lambda: _generate(
            client, model_name, [_image_part(local_path), PROMPT_LABEL_FRAME], LabelFrameSchema
        ),
    )
    return _label_frame(answer)


async def async_find_picture_pages(hass: HomeAssistant, wine: dict[str, Any]) -> list[str]:
    """Web pages that may show a picture of a wine."""
    client, model_name = await _async_get_client_and_model(hass)
    contents = picture_pages_prompt(hass, wine) + PROMPT_JSON_ANSWER.format(
        keys=", ".join(PicturePagesSchema.model_fields)
    )
    answer, sources = await _async_ask(
        hass,
        "picture search",
        lambda: _generate_grounded(client, model_name, contents, PicturePagesSchema),
    )
    # The pages Google found exist; one the model wrote down may not.
    return web_pages([*answer.values(), *sources])


async def async_recommend(hass: HomeAssistant, prompt: str) -> dict[str, Any]:
    """Choose wines from the list in the prompt; see recommend.py."""
    client, model_name = await _async_get_client_and_model(hass)
    return await _async_ask(
        hass,
        "recommendation",
        lambda: _generate(client, model_name, prompt, RecommendationSchema),
    )


async def async_extract_barcode_from_image(
    hass: HomeAssistant,
    image_path: str,
) -> dict[str, Any]:
    """Scan an uploaded image to detect and extract numeric barcode strings using Gemini."""
    local_path = await async_label_file(hass, image_path)
    client, model_name = await _async_get_client_and_model(hass)

    raw_json = await _async_ask(
        hass,
        "barcode scanning",
        lambda: _generate(
            client,
            model_name,
            [_image_part(local_path), PROMPT_BARCODE_EXTRACTION],
            BarcodeSchema,
        ),
    )
    # Only the digits: the lookup goes by them, and the card shows them.
    return {"barcode": re.sub(r"\D", "", str(raw_json.get("barcode") or ""))}
