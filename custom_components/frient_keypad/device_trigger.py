"""Device triggers for every keypad action.

Lets you pick "Keypad: disarm" (and so on) as a trigger in the automation
editor, optionally only for a valid code or for one named user. Under the
hood each device trigger is just an event trigger on frient_keypad_event.
"""

from __future__ import annotations

from typing import Any

import voluptuous as vol

from homeassistant.components.device_automation import DEVICE_TRIGGER_BASE_SCHEMA
from homeassistant.components.homeassistant.triggers import event as event_trigger
from homeassistant.const import CONF_DEVICE_ID, CONF_DOMAIN, CONF_PLATFORM, CONF_TYPE
from homeassistant.core import CALLBACK_TYPE, HomeAssistant
from homeassistant.helpers import config_validation as cv
from homeassistant.helpers.trigger import TriggerActionType, TriggerInfo
from homeassistant.helpers.typing import ConfigType

from .const import (
    ALL_EVENT_TYPES,
    ATTR_CODE_VALID,
    ATTR_TYPE,
    ATTR_USER,
    DOMAIN,
    EVENT_KEYPAD,
    TYPE_ARM_AWAY,
    TYPE_ARM_HOME,
    TYPE_ARM_NIGHT,
    TYPE_DISARM,
)

CONF_USER = "user"
CONF_VALID_CODE_ONLY = "valid_code_only"
CODE_TYPES = (TYPE_ARM_AWAY, TYPE_ARM_HOME, TYPE_ARM_NIGHT, TYPE_DISARM)

TRIGGER_SCHEMA = DEVICE_TRIGGER_BASE_SCHEMA.extend(
    {
        vol.Required(CONF_TYPE): vol.In(ALL_EVENT_TYPES),
        vol.Optional(CONF_USER): cv.string,
        vol.Optional(CONF_VALID_CODE_ONLY): cv.boolean,
    }
)


async def async_get_triggers(hass: HomeAssistant, device_id: str) -> list[dict[str, Any]]:
    """List the triggers of a keypad device."""
    return [
        {
            CONF_PLATFORM: "device",
            CONF_DOMAIN: DOMAIN,
            CONF_DEVICE_ID: device_id,
            CONF_TYPE: type_,
        }
        for type_ in ALL_EVENT_TYPES
    ]


async def async_get_trigger_capabilities(
    hass: HomeAssistant, config: ConfigType
) -> dict[str, vol.Schema]:
    """Extra fields: filter by user (from the code list) or valid code."""
    if config[CONF_TYPE] in CODE_TYPES:
        return {
            "extra_fields": vol.Schema(
                {
                    vol.Optional(CONF_VALID_CODE_ONLY, default=False): cv.boolean,
                    vol.Optional(CONF_USER): cv.string,
                }
            )
        }
    return {}


async def async_attach_trigger(
    hass: HomeAssistant,
    config: ConfigType,
    action: TriggerActionType,
    trigger_info: TriggerInfo,
) -> CALLBACK_TYPE:
    """Attach an event trigger on the keypad bus event."""
    event_data: dict[str, Any] = {
        CONF_DEVICE_ID: config[CONF_DEVICE_ID],
        ATTR_TYPE: config[CONF_TYPE],
    }
    if config.get(CONF_USER):
        event_data[ATTR_USER] = config[CONF_USER]
    if config.get(CONF_VALID_CODE_ONLY):
        event_data[ATTR_CODE_VALID] = True
    event_config = event_trigger.TRIGGER_SCHEMA(
        {
            event_trigger.CONF_PLATFORM: "event",
            event_trigger.CONF_EVENT_TYPE: EVENT_KEYPAD,
            event_trigger.CONF_EVENT_DATA: event_data,
        }
    )
    return await event_trigger.async_attach_trigger(
        hass, event_config, action, trigger_info, platform_type="device"
    )
