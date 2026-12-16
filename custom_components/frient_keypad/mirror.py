"""Mirror mode: drive an existing alarm_control_panel (e.g. Alarmo, manual).

Used in "Control an existing alarm panel" mode. When someone types a code
and presses a button, MirrorBridge calls the matching action on the chosen
alarm panel (alarm_arm_away, alarm_disarm ...) with that code. If the panel
refuses (wrong code), the keypad shows "invalid code". Whenever the panel's
state changes, for any reason, the keypad is told so its lights and
countdowns match. Works with any alarm_control_panel entity.
"""

from __future__ import annotations

import logging

from homeassistant.core import Event, EventStateChangedData, HomeAssistant, callback
from homeassistant.exceptions import HomeAssistantError
from homeassistant.helpers.event import async_track_state_change_event

from .const import (
    CONF_EMERGENCY_TRIGGERS,
    CONF_ENTRY_DELAY,
    CONF_EXIT_DELAY,
    CONF_TARGET_ENTITY,
    TYPE_ARM_AWAY,
    TYPE_ARM_HOME,
    TYPE_ARM_NIGHT,
    TYPE_DISARM,
    TYPE_EMERGENCY,
    TYPE_TO_Z2M_ARM,
)
from .keypad import FrientKeypad, KeypadRequest, ha_state_to_panel

_LOGGER = logging.getLogger(__name__)

SERVICE_FOR_TYPE = {
    TYPE_ARM_AWAY: "alarm_arm_away",
    TYPE_ARM_HOME: "alarm_arm_home",
    TYPE_ARM_NIGHT: "alarm_arm_night",
    TYPE_DISARM: "alarm_disarm",
}
ARMED_STATE_FOR_TYPE = {
    TYPE_ARM_AWAY: "armed_away",
    TYPE_ARM_HOME: "armed_home",
    TYPE_ARM_NIGHT: "armed_night",
}


class MirrorBridge:
    """Forward keypad requests to a target alarm entity and mirror its state."""

    def __init__(self, hass: HomeAssistant, keypad: FrientKeypad) -> None:
        """Initialise."""
        self.hass = hass
        self.keypad = keypad
        self.target: str = keypad.options[CONF_TARGET_ENTITY]
        self._unsub = None

    @callback
    def async_start(self) -> None:
        """Start listening."""
        self.keypad.request_handler = self.async_handle_request
        self.keypad.panel_status_provider = self.current_panel_status
        self._unsub = async_track_state_change_event(
            self.hass, [self.target], self._state_changed
        )
        self.hass.async_create_task(self.keypad.async_push_panel_status())

    @callback
    def async_stop(self) -> None:
        """Stop listening."""
        if self._unsub:
            self._unsub()
            self._unsub = None
        self.keypad.request_handler = None
        self.keypad.panel_status_provider = None

    def current_panel_status(self) -> tuple[str, int | None] | None:
        """Panel status for the target's current state."""
        state = self.hass.states.get(self.target)
        if state is None:
            return None
        mode = ha_state_to_panel(state.state)
        if mode is None:
            return None
        delay = None
        if mode in ("exit_delay", "entry_delay"):
            raw = state.attributes.get("delay")
            if isinstance(raw, (int, float)):
                delay = int(raw)
            elif mode == "exit_delay":
                delay = self.keypad.options.get(CONF_EXIT_DELAY)
            else:
                delay = self.keypad.options.get(CONF_ENTRY_DELAY)
        return mode, delay

    @callback
    def _state_changed(self, event: Event[EventStateChangedData]) -> None:
        self.hass.async_create_task(self.keypad.async_push_panel_status())

    async def async_handle_request(self, request: KeypadRequest) -> None:
        """Handle a keypad request."""
        if request.type == TYPE_EMERGENCY:
            if self.keypad.options.get(CONF_EMERGENCY_TRIGGERS, True):
                await self._call("alarm_trigger", None)
            return

        if not request.authorised:
            await request.async_respond("invalid_code")
            return

        state = self.hass.states.get(self.target)
        current = state.state if state else None
        if request.type == TYPE_DISARM and current == "disarmed":
            await request.async_respond("already_disarmed")
            return
        if current == ARMED_STATE_FOR_TYPE.get(request.type):
            await request.async_respond(TYPE_TO_Z2M_ARM[request.type])
            return

        try:
            await self._call(SERVICE_FOR_TYPE[request.type], request.code)
        except HomeAssistantError as err:
            _LOGGER.info("%s refused keypad request: %s", self.target, err)
            await request.async_respond("invalid_code")
            await self.keypad.async_push_panel_status()
            return
        await request.async_respond(TYPE_TO_Z2M_ARM[request.type])
        await self.keypad.async_push_panel_status()

    async def _call(self, service: str, code: str | None) -> None:
        data = {"entity_id": self.target}
        if code:
            data["code"] = code
        await self.hass.services.async_call(
            "alarm_control_panel", service, data, blocking=True
        )
