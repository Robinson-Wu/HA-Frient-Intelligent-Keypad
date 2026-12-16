"""Event entity: one event per keypad action.

event.<keypad>_last_action changes every time something happens on the
keypad (arm, disarm, emergency, wrong code, tamper, battery). Its event_type
says what happened; user, code_valid and zone are attributes. The PIN itself
is never stored here.
"""

from __future__ import annotations

from typing import Any

from homeassistant.components.event import EventEntity
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .const import (
    ALL_EVENT_TYPES,
    ATTR_ACTION,
    ATTR_CODE_VALID,
    ATTR_REQUESTED,
    ATTR_USER,
    ATTR_ZONE,
    SIGNAL_ACTION,
)
from .keypad import FrientKeypad

# Never put the PIN in entity attributes (they end up in the recorder).
EXPOSED = (ATTR_ACTION, ATTR_CODE_VALID, ATTR_USER, ATTR_ZONE, ATTR_REQUESTED)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up the event entity."""
    keypad: FrientKeypad = entry.runtime_data
    async_add_entities([FrientKeypadEvent(keypad)])


class FrientKeypadEvent(EventEntity):
    """Fires on every key action, tamper and battery change."""

    _attr_has_entity_name = True
    _attr_translation_key = "keypad"
    _attr_event_types = list(ALL_EVENT_TYPES)
    _attr_should_poll = False

    def __init__(self, keypad: FrientKeypad) -> None:
        """Initialise."""
        self.keypad = keypad
        self._attr_unique_id = f"{keypad.unique_id}_event"
        self._attr_device_info = keypad.device_info

    async def async_added_to_hass(self) -> None:
        """Subscribe to keypad actions."""
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_ACTION.format(self.keypad.entry.entry_id),
                self._handle_action,
            )
        )

    @callback
    def _handle_action(self, type_: str, data: dict[str, Any]) -> None:
        self._trigger_event(
            type_, {k: data[k] for k in EXPOSED if data.get(k) is not None}
        )
        self.async_write_ha_state()
