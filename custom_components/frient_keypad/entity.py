"""Base entity for the keypad.

Shared plumbing for the sensors: each entity belongs to the keypad's device,
shows as unavailable until Zigbee2MQTT has reported its value, and redraws
itself whenever keypad.py says a new message arrived.
"""

from __future__ import annotations

from homeassistant.core import callback
from homeassistant.helpers.dispatcher import async_dispatcher_connect
from homeassistant.helpers.entity import Entity

from .const import SIGNAL_STATE
from .keypad import FrientKeypad


class FrientKeypadEntity(Entity):
    """Entity fed from the Zigbee2MQTT state payload."""

    _attr_has_entity_name = True
    _attr_should_poll = False

    def __init__(self, keypad: FrientKeypad, key: str) -> None:
        """Initialise."""
        self.keypad = keypad
        self._key = key
        self._attr_unique_id = f"{keypad.unique_id}_{key}"
        self._attr_device_info = keypad.device_info

    @property
    def available(self) -> bool:
        """Available once Zigbee2MQTT has reported the value."""
        return self._key in self.keypad.state

    async def async_added_to_hass(self) -> None:
        """Subscribe to state updates."""
        await super().async_added_to_hass()
        self.async_on_remove(
            async_dispatcher_connect(
                self.hass,
                SIGNAL_STATE.format(self.keypad.entry.entry_id),
                self._handle_update,
            )
        )

    @callback
    def _handle_update(self) -> None:
        self.async_write_ha_state()
