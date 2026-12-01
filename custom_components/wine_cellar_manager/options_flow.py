from __future__ import annotations

import re
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import OptionsFlow
from homeassistant.helpers.selector import (
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    DEFAULT_GEMINI_MODEL,
    OPTION_GEMINI_API_KEY,
    OPTION_GEMINI_MODEL,
)

# A model name such as "gemini-3.6-flash" (the SDK's "models/" prefix is
# accepted and dropped): not a URL, nothing with spaces.
_MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


class WineCellarManagerOptionsFlowHandler(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        errors: dict[str, str] = {}
        if user_input is not None:
            key = str(user_input.get(OPTION_GEMINI_API_KEY) or "").strip()
            model = str(user_input.get(OPTION_GEMINI_MODEL) or "").strip()
            model = model.removeprefix("models/")

            # A URL pasted where the key goes.
            if "googleapis.com" in key or "://" in key:
                errors[OPTION_GEMINI_API_KEY] = "invalid_api_key"
            if model and not _MODEL_NAME.match(model):
                errors[OPTION_GEMINI_MODEL] = "invalid_model"

            if not errors:
                options = {OPTION_GEMINI_API_KEY: key}
                # The default is not stored, so a later default reaches this
                # install too; only a model the user picked is kept.
                if model and model != DEFAULT_GEMINI_MODEL:
                    options[OPTION_GEMINI_MODEL] = model
                return self.async_create_entry(data=options)

        schema = vol.Schema(
            {
                # Suggested values, not defaults: a default would put the old
                # value back when the field is cleared.
                vol.Optional(OPTION_GEMINI_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Optional(OPTION_GEMINI_MODEL): str,
            }
        )
        current = {
            OPTION_GEMINI_API_KEY: self.config_entry.options.get(OPTION_GEMINI_API_KEY, ""),
            OPTION_GEMINI_MODEL: self.config_entry.options.get(OPTION_GEMINI_MODEL)
            or DEFAULT_GEMINI_MODEL,
        }
        return self.async_show_form(
            step_id="init",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or current),
            errors=errors,
        )
