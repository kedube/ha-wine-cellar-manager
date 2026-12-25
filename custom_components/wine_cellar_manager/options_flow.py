from __future__ import annotations

import re
from typing import Any

import voluptuous as vol
from homeassistant.config_entries import OptionsFlow
from homeassistant.const import ATTR_SUPPORTED_FEATURES
from homeassistant.core import HomeAssistant
from homeassistant.helpers.selector import (
    BooleanSelector,
    EntitySelector,
    EntitySelectorConfig,
    SelectSelector,
    SelectSelectorConfig,
    SelectSelectorMode,
    TextSelector,
    TextSelectorConfig,
    TextSelectorType,
)

from .const import (
    DEFAULT_GEMINI_MODEL,
    OPTION_AI_TASK_ENTITY,
    OPTION_CLIMATE_ALERTS,
    OPTION_GEMINI_API_KEY,
    OPTION_GEMINI_MODEL,
    OPTION_LOOKUP_SITE,
    OPTION_NOTIFY,
    OPTION_PICTURE_SEARCH,
    OPTION_REMINDER,
    OPTION_VOICE,
    REMINDERS,
)
from .lookup_site import clean_lookup_site, default_lookup_site, lookup_site

# A model name such as "gemini-3.6-flash" (the SDK's "models/" prefix is
# accepted and dropped): not a URL, nothing with spaces.
_MODEL_NAME = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")


# AITaskEntityFeature.GENERATE_DATA | SUPPORT_ATTACHMENTS: answers questions about
# an image. Written out, since ai_task may not be loaded (or, before Home
# Assistant 2025.8, cannot read images: no entity then has the second one).
AI_TASK_READS_IMAGES = 1 | 2


def _ai_task_selector(hass: HomeAssistant, current: str | None) -> EntitySelector | None:
    """The picker for an AI that can read a label, or None when there is none.

    The entities are listed here because a picker's own feature filter shows
    those with any of the features, not all. The current choice stays listed
    even when its AI is gone, so the form still shows it and can be saved.
    """
    entities = [
        state.entity_id
        for state in hass.states.async_all("ai_task")
        if state.attributes.get(ATTR_SUPPORTED_FEATURES, 0) & AI_TASK_READS_IMAGES
        == AI_TASK_READS_IMAGES
    ]
    if current and current not in entities:
        entities.append(current)
    if not entities:
        return None
    return EntitySelector(EntitySelectorConfig(include_entities=entities))


def _notify_actions(hass: HomeAssistant, current: list[str]) -> list[str]:
    """The actions that can send a message: a phone, a speaker, an e-mail.

    Those chosen before stay listed, even when they are gone.
    """
    # send_message needs a notify entity; the last one shows messages in Home
    # Assistant, which is what happens when nothing is chosen.
    found = set(hass.services.async_services().get("notify", {})) - {
        "send_message", "persistent_notification",
    }
    return sorted({f"notify.{name}" for name in found} | set(current))


# The options that each step of the form is about.
_AI_OPTIONS = (
    OPTION_AI_TASK_ENTITY, OPTION_GEMINI_API_KEY, OPTION_GEMINI_MODEL, OPTION_LOOKUP_SITE,
    OPTION_PICTURE_SEARCH, OPTION_VOICE,
)
_MESSAGE_OPTIONS = (OPTION_REMINDER, OPTION_CLIMATE_ALERTS, OPTION_NOTIFY)


class WineCellarManagerOptionsFlowHandler(OptionsFlow):
    async def async_step_init(self, user_input: dict[str, Any] | None = None):
        return self.async_show_menu(step_id="init", menu_options=["ai", "messages"])

    def _save(self, step: tuple[str, ...], options: dict[str, Any]):
        """Store the options of one step, keeping those of the other."""
        others = {
            key: value for key, value in self.config_entry.options.items() if key not in step
        }
        return self.async_create_entry(data={**others, **options})

    async def async_step_messages(self, user_input: dict[str, Any] | None = None):
        if user_input is not None:
            options: dict[str, Any] = {}
            if (reminder := user_input.get(OPTION_REMINDER, "off")) != "off":
                options[OPTION_REMINDER] = reminder
            if user_input.get(OPTION_CLIMATE_ALERTS):
                options[OPTION_CLIMATE_ALERTS] = True
            if user_input.get(OPTION_NOTIFY):
                options[OPTION_NOTIFY] = user_input[OPTION_NOTIFY]
            return self._save(_MESSAGE_OPTIONS, options)

        current = self.config_entry.options
        chosen = list(current.get(OPTION_NOTIFY) or [])
        actions = _notify_actions(self.hass, chosen)
        schema = vol.Schema({
            vol.Required(OPTION_REMINDER): SelectSelector(SelectSelectorConfig(
                options=list(REMINDERS),
                translation_key=OPTION_REMINDER,
                mode=SelectSelectorMode.DROPDOWN,
            )),
            vol.Optional(OPTION_CLIMATE_ALERTS): BooleanSelector(),
            **(
                {
                    vol.Optional(OPTION_NOTIFY): SelectSelector(SelectSelectorConfig(
                        options=actions, multiple=True, mode=SelectSelectorMode.DROPDOWN
                    ))
                }
                if actions
                else {}
            ),
        })
        return self.async_show_form(
            step_id="messages",
            data_schema=self.add_suggested_values_to_schema(schema, {
                OPTION_REMINDER: current.get(OPTION_REMINDER, "off"),
                OPTION_CLIMATE_ALERTS: current.get(OPTION_CLIMATE_ALERTS, False),
                OPTION_NOTIFY: chosen,
            }),
            last_step=True,
        )

    async def async_step_ai(self, user_input: dict[str, Any] | None = None):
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

            site_text = str(user_input.get(OPTION_LOOKUP_SITE) or "").strip()
            site = clean_lookup_site(site_text) if site_text else None
            if site_text and not site:
                errors[OPTION_LOOKUP_SITE] = "invalid_site"

            if not errors:
                options = {OPTION_GEMINI_API_KEY: key}
                # The default is not stored, so a later default reaches this
                # install too; only a model the user picked is kept.
                if model and model != DEFAULT_GEMINI_MODEL:
                    options[OPTION_GEMINI_MODEL] = model
                if user_input.get(OPTION_AI_TASK_ENTITY):
                    options[OPTION_AI_TASK_ENTITY] = user_input[OPTION_AI_TASK_ENTITY]
                # Like the model: only a site of the user's own choosing.
                if site and site != default_lookup_site(self.hass):
                    options[OPTION_LOOKUP_SITE] = site
                if user_input.get(OPTION_PICTURE_SEARCH):
                    options[OPTION_PICTURE_SEARCH] = True
                if user_input.get(OPTION_VOICE):
                    options[OPTION_VOICE] = True
                return self._save(_AI_OPTIONS, options)

        ai_task_entity = self.config_entry.options.get(OPTION_AI_TASK_ENTITY)
        ai_task_selector = _ai_task_selector(self.hass, ai_task_entity)
        schema = vol.Schema(
            {
                **(
                    {vol.Optional(OPTION_AI_TASK_ENTITY): ai_task_selector}
                    if ai_task_selector
                    else {}
                ),
                # Suggested values, not defaults: a default would put the old
                # value back when the field is cleared.
                vol.Optional(OPTION_GEMINI_API_KEY): TextSelector(
                    TextSelectorConfig(type=TextSelectorType.PASSWORD)
                ),
                vol.Optional(OPTION_GEMINI_MODEL): str,
                vol.Optional(OPTION_LOOKUP_SITE): str,
                vol.Optional(OPTION_PICTURE_SEARCH): BooleanSelector(),
                vol.Optional(OPTION_VOICE): BooleanSelector(),
            }
        )
        current = {
            OPTION_AI_TASK_ENTITY: ai_task_entity,
            OPTION_GEMINI_API_KEY: self.config_entry.options.get(OPTION_GEMINI_API_KEY, ""),
            OPTION_GEMINI_MODEL: self.config_entry.options.get(OPTION_GEMINI_MODEL)
            or DEFAULT_GEMINI_MODEL,
            OPTION_LOOKUP_SITE: lookup_site(self.hass, self.config_entry.options),
            OPTION_PICTURE_SEARCH: self.config_entry.options.get(OPTION_PICTURE_SEARCH, False),
            OPTION_VOICE: self.config_entry.options.get(OPTION_VOICE, False),
        }
        return self.async_show_form(
            step_id="ai",
            data_schema=self.add_suggested_values_to_schema(schema, user_input or current),
            errors=errors,
        )
