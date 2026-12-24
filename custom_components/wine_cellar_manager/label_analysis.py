"""What is asked of the AI that reads labels and barcodes, whichever one it is.

gemini_vision (the user's own Gemini key) and ai_task_vision (an AI Task entity
of Home Assistant) send these prompts and answer in these shapes. Imports
pydantic, so it is only imported in the executor (see ws_unified_analyze).
"""
from __future__ import annotations

from homeassistant.core import HomeAssistant
from pydantic import BaseModel, Field

from .lookup_site import GO_UPC, SAQ, lookup_site
from .storage import async_get_store
from .websocket_api import _loaded_entry_data


# The answers' shapes. A schema makes the AI answer in exactly this JSON.
class WineSchema(BaseModel):
    """A wine, whatever its vintage: what a barcode can tell."""

    wine_name: str | None = Field(None, description="Full commercial name or specific cuvée name of the wine (exclude volume like 750ml).")
    producer: str | None = Field(None, description="The specific winery, chateau, domain, or vineyard producer company.")
    region: str | None = Field(None, description="The wine region (e.g., Bordeaux, Tuscany, Napa Valley). Exclude regulatory suffixes like AOC or DOCG.")
    country: str | None = Field(None, description="The origin country (e.g., France, Italy, Canada).")
    varietal: str | None = Field(None, description="The grape variety or varieties (e.g., Cabernet-Sauvignon, or Chardonnay).")
    wine_type: str | None = Field(None, description='Must be exactly one of these strings: "red", "white", "rosé", "sparkling", "orange", "sweet", or "other".')
    price: float | None = Field(None, description="The current retail price, in the currency given in the instructions, as a float number (e.g., 24.95).")
    serving_temp: float | None = Field(None, description="Recommended serving temperature in Celsius as a float or integer, if guessable.")
    alcohol_pct: float | None = Field(None, description="The explicit alcohol level percentage extracted from the label as a float number (e.g., 13.5).")
    notes: str | None = Field(None, description="Brief sensory description, aging potential comment, or food pairing suggestion.")
    saq_url: str | None = Field(None, description="The official SAQ.com URL string for this product web page (e.g., https://saq.com).")


class WineAnalysisSchema(WineSchema):
    """The bottle in a label photo."""

    vintage: int | None = Field(None, description="Year of harvest as an integer.")
    aging_start_year: int | None = Field(None, description="Estimated starting year when this specific vintage enters its optimal drinking window.")
    aging_end_year: int | None = Field(None, description="Estimated final year of its peak drinking window.")
    # Where the label is in the photo: the card turns it upright and crops it
    # (see _label_frame). One number per edge, as an AI Task has no lists.
    letters_point: str | None = Field(None, description='The side of the photo the tops of the label\'s letters point to: "up" if the text already reads normally, else "left", "right" or "down".')
    label_left: float | None = Field(None, description="Left edge of the label in the photo as given, from 0 (left side of the photo) to 1000 (right side).")
    label_top: float | None = Field(None, description="Top edge of the label in the photo as given, from 0 (top of the photo) to 1000 (bottom).")
    label_right: float | None = Field(None, description="Right edge of the label in the photo as given, from 0 (left side of the photo) to 1000 (right side).")
    label_bottom: float | None = Field(None, description="Bottom edge of the label in the photo as given, from 0 (top of the photo) to 1000 (bottom).")


class BarcodeSchema(BaseModel):
    barcode: str | None = Field(None, description="The text string of the numeric barcode digits found, or null if no barcode is visible.")


_PROMPT_LABEL_ANALYSIS = """
You are an expert sommelier and wine label scanner. Carefully analyze this image of a wine label.
CRITICAL DIRECTIONS:
1. Do NOT confuse the 'producer' (the company, chateau, winery, estate, or maison who made it) with the 'wine_name' (the specific cuvée, brand name, or grape designation).
2. Look closely at the fine print on the neck, back, or bottom edges of the label to find the alcohol level percentage.
3. Give 'saq_url' only if you know the exact SAQ.com product page of this wine. Never build or guess a URL; otherwise leave it null.
4. Give its current retail price in {currency} in 'price' only if you know it (if the currency is CAD and the wine is sold at the SAQ, the SAQ price); otherwise leave it null.
5. Give the box around the whole main label, not the bottle, in 'label_left', 'label_top', 'label_right' and 'label_bottom': thousandths of the photo's width or height, never pixels. Measure it in the photo exactly as given, even if it is sideways or upside down.
"""

PROMPT_BARCODE_EXTRACTION = """
Analyze this image. Find the barcode on the bottle (especially look for a 14-digit SAQ barcode if applicable).
"""

# A barcode's digits say nothing about the wine: it has to be looked up, so
# this prompt needs an AI that can search the web.
_PROMPT_BARCODE_LOOKUP = """
Search the web for the wine sold under the barcode (GTIN, UPC, EAN or SAQ code) {barcode}, starting with {site}.
Only describe a wine whose product page you found for exactly this barcode. If you find none, answer with every field null; never guess from the digits.
Do NOT confuse the 'producer' (the winery, chateau or estate) with the 'wine_name' (the cuvée or brand).
The same barcode is used for several vintages, so do not mention a vintage in any field, not even in 'wine_name'.
Give 'price' in {currency} only if a page you found states it.
"""
_PROMPT_SAQ_URL = "Give 'saq_url' only if you found the wine's SAQ.com page.\n"
# Searching the SAQ too would use up searches, which AIs limit per request.
_PROMPT_NO_SAQ = "Do not search SAQ.com, and give no 'saq_url'.\n"


def _currency(hass: HomeAssistant) -> str:
    return hass.config.currency or "CAD"


def label_prompt(hass: HomeAssistant) -> str:
    """The instructions for reading a label photo."""
    return _PROMPT_LABEL_ANALYSIS.format(currency=_currency(hass))


def barcode_lookup_prompt(hass: HomeAssistant, barcode: str) -> str:
    """The instructions for finding the wine sold under a barcode."""
    entry_data = _loaded_entry_data(hass)
    site = lookup_site(hass, entry_data["entry"].options if entry_data else {})
    if site == GO_UPC:
        # Its page for a barcode, for an AI that can open one.
        site = f"{GO_UPC} (https://{GO_UPC}/search?q={barcode})"
    return _PROMPT_BARCODE_LOOKUP.format(
        barcode=barcode, currency=_currency(hass), site=site
    ) + (_PROMPT_SAQ_URL if site == SAQ else _PROMPT_NO_SAQ)


async def async_label_file(hass: HomeAssistant, image_path: str) -> str:
    """Return the label's path on disk.

    Only images under <config>/www/wine_labels are read, so a crafted path can
    never send another file (secrets.yaml, say) to an AI.
    """
    local_path = await async_get_store(hass).async_label_file(image_path)
    if not local_path:
        raise ValueError("Only uploaded label images can be analyzed.")
    return local_path
