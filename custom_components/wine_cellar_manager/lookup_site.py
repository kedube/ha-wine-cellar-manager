"""The website where the search for a barcode's wine starts."""
from __future__ import annotations

import re
from collections.abc import Mapping
from typing import Any

from homeassistant.core import HomeAssistant

from .const import OPTION_LOOKUP_SITE

SAQ = "saq.com"
# A general barcode database that knows wines sold in the US and elsewhere.
GO_UPC = "go-upc.com"

_DOMAIN = re.compile(r"^(?:[a-z0-9](?:[a-z0-9-]*[a-z0-9])?\.)+[a-z]{2,}$")


def default_lookup_site(hass: HomeAssistant) -> str:
    """The site used when the options hold none: SAQ only sells in Canada."""
    return SAQ if hass.config.currency == "CAD" else GO_UPC


def lookup_site(hass: HomeAssistant, options: Mapping[str, Any]) -> str:
    """The site to start at."""
    return options.get(OPTION_LOOKUP_SITE) or default_lookup_site(hass)


def clean_lookup_site(text: str) -> str | None:
    """The bare domain of a site as typed or pasted; None if it is not one."""
    site = re.sub(r"^https?://", "", text.strip().lower()).split("/")[0].removeprefix("www.")
    return site if _DOMAIN.match(site) else None
