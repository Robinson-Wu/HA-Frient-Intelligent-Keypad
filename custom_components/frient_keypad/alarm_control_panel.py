"""Built-in alarm panel driven by the keypad (panel mode).

Only used in "Built-in alarm panel" mode. It is a small, complete alarm panel
of its own: it checks the code typed on the keypad, runs the exit delay,
entry delay and siren time, remembers its state over a restart, and keeps the
keypad's lights in step. Your own automations decide what sets it off (call
alarm_control_panel.alarm_trigger from a door sensor) and what sounds.
"""

from __future__ import annotations

from datetime import datetime
import logging
from typing import Any

from homeassistant.components.alarm_control_panel import (
    AlarmControlPanelEntity,
    AlarmControlPanelEntityFeature,
    AlarmControlPanelState,
    CodeFormat,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers.entity_platform import AddEntitiesCallback
from homeassistant.helpers.event import async_call_later
from homeassistant.helpers.restore_state import RestoreEntity

from .const import (
    CONF_EMERGENCY_TRIGGERS,
    CONF_ENTRY_DELAY,
    CONF_EXIT_DELAY,
    CONF_TRIGGER_TIME,
    DEFAULT_ENTRY_DELAY,
    DEFAULT_EXIT_DELAY,
    DEFAULT_TRIGGER_TIME,
    DOMAIN,
    MODE_PANEL,
    TYPE_ARM_AWAY,
    TYPE_ARM_HOME,
    TYPE_ARM_NIGHT,
    TYPE_DISARM,
    TYPE_EMERGENCY,
    TYPE_TO_Z2M_ARM,
)
from .keypad import FrientKeypad, KeypadRequest, ha_state_to_panel

_LOGGER = logging.getLogger(__name__)

ARMED_FOR_TYPE = {
    TYPE_ARM_AWAY: AlarmControlPanelState.ARMED_AWAY,
    TYPE_ARM_HOME: AlarmControlPanelState.ARMED_HOME,
    TYPE_ARM_NIGHT: AlarmControlPanelState.ARMED_NIGHT,
}
ARMED_STATES = set(ARMED_FOR_TYPE.values())


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up the alarm panel in panel mode only."""
    keypad: FrientKeypad = entry.runtime_data
    if keypad.mode == MODE_PANEL:
        async_add_entities([FrientKeypadAlarm(keypad)])


class FrientKeypadAlarm(AlarmControlPanelEntity, RestoreEntity):
    """A simple alarm panel whose keypad is the Frient keypad."""

    _attr_has_entity_name = True
    _attr_name = None
    _attr_translation_key = "alarm"
    _attr_supported_features = (
        AlarmControlPanelEntityFeature.ARM_HOME
        | AlarmControlPanelEntityFeature.ARM_AWAY
        | AlarmControlPanelEntityFeature.ARM_NIGHT
        | AlarmControlPanelEntityFeature.TRIGGER
    )

    def __init__(self, keypad: FrientKeypad) -> None:
        """Initialise."""
        self.keypad = keypad
        self._attr_unique_id = f"{keypad.unique_id}_alarm"
        self._attr_device_info = keypad.device_info
        self._state = AlarmControlPanelState.DISARMED
        self._next_state: AlarmControlPanelState | None = None
        self._armed_state: AlarmControlPanelState | None = None
        self._timer: CALLBACK_TYPE | None = None
        self._timer_ends: float | None = None
        self._attr_changed_by = None

    # ----------------------------------------------------------- properties
    @property
    def alarm_state(self) -> AlarmControlPanelState:
        """Current state."""
        return self._state

    @property
    def code_format(self) -> CodeFormat | None:
        """Code format for the UI."""
        codes = self.keypad.codes
        if not codes:
            return None
        if all(c.isdigit() for c in codes):
            return CodeFormat.NUMBER
        return CodeFormat.TEXT

    @property
    def code_arm_required(self) -> bool:
        """Whether arming from the UI needs a code."""
        return bool(self.keypad.codes) and self.keypad.arm_requires_code

    @property
    def extra_state_attributes(self) -> dict[str, Any]:
        """Extra attributes."""
        return {
            "next_state": self._next_state,
            "armed_state": self._armed_state,
            "delay_remaining": self._delay_remaining(),
        }

    def _opt(self, key: str, default: int) -> int:
        return int(self.keypad.options.get(key, default))

    def _delay_remaining(self) -> int | None:
        if self._timer_ends is None:
            return None
        return max(0, round(self._timer_ends - self.hass.loop.time()))

    # ------------------------------------------------------------ lifecycle
    async def async_added_to_hass(self) -> None:
        """Restore state and hook into the keypad."""
        await super().async_added_to_hass()
        if (last := await self.async_get_last_state()) is not None:
            attrs = last.attributes
            restored: str | None = last.state
            if restored == AlarmControlPanelState.ARMING:
                restored = attrs.get("next_state")
            elif restored in (
                AlarmControlPanelState.PENDING,
                AlarmControlPanelState.TRIGGERED,
            ):
                restored = attrs.get("armed_state") or AlarmControlPanelState.DISARMED
            try:
                self._state = AlarmControlPanelState(restored)
            except ValueError:
                self._state = AlarmControlPanelState.DISARMED
            if self._state in ARMED_STATES:
                self._armed_state = self._state
            self._attr_changed_by = last.attributes.get("changed_by")
        self.keypad.request_handler = self._async_handle_request
        self.keypad.panel_status_provider = self._panel_status
        self.async_on_remove(self._detach)
        await self.keypad.async_push_panel_status()

    @callback
    def _detach(self) -> None:
        self._cancel_timer()
        if self.keypad.request_handler == self._async_handle_request:
            self.keypad.request_handler = None
            self.keypad.panel_status_provider = None

    def _panel_status(self) -> tuple[str, int | None] | None:
        mode = ha_state_to_panel(self._state)
        return (mode, self._delay_remaining()) if mode else None

    # ------------------------------------------------------- state machine
    def _cancel_timer(self) -> None:
        if self._timer:
            self._timer()
        self._timer = None
        self._timer_ends = None

    def _start_timer(self, seconds: int, action) -> None:
        self._cancel_timer()
        self._timer_ends = self.hass.loop.time() + seconds
        self._timer = async_call_later(self.hass, seconds, action)

    async def _async_set(
        self, state: AlarmControlPanelState, changed_by: str | None = None
    ) -> None:
        self._state = state
        if changed_by is not None:
            self._attr_changed_by = changed_by
        self.async_write_ha_state()
        await self.keypad.async_push_panel_status()

    async def _async_disarm(self, changed_by: str | None) -> None:
        self._cancel_timer()
        self._next_state = None
        self._armed_state = None
        await self._async_set(AlarmControlPanelState.DISARMED, changed_by)

    async def _async_arm(self, target: AlarmControlPanelState, changed_by: str | None) -> None:
        self._cancel_timer()
        delay = self._opt(CONF_EXIT_DELAY, DEFAULT_EXIT_DELAY)
        if delay <= 0:
            await self._async_armed(target, changed_by)
            return
        self._next_state = target

        async def _done(_now: datetime) -> None:
            self._timer = None
            self._timer_ends = None
            await self._async_armed(target, None)

        self._start_timer(delay, _done)
        await self._async_set(AlarmControlPanelState.ARMING, changed_by)

    async def _async_armed(self, target: AlarmControlPanelState, changed_by: str | None) -> None:
        self._next_state = None
        self._armed_state = target
        await self._async_set(target, changed_by)

    async def _async_trigger(self, immediate: bool, changed_by: str | None) -> None:
        if self._state == AlarmControlPanelState.TRIGGERED:
            return
        if self._state == AlarmControlPanelState.ARMING:
            # Triggered during exit delay: keep the target as the armed state.
            self._armed_state = self._next_state
        entry_delay = self._opt(CONF_ENTRY_DELAY, DEFAULT_ENTRY_DELAY)
        if (
            not immediate
            and self._state in ARMED_STATES
            and entry_delay > 0
        ):
            async def _go(_now: datetime) -> None:
                self._timer = None
                self._timer_ends = None
                await self._async_triggered(None)

            self._start_timer(entry_delay, _go)
            await self._async_set(AlarmControlPanelState.PENDING, changed_by)
            return
        if self._state == AlarmControlPanelState.PENDING and not immediate:
            return
        await self._async_triggered(changed_by)

    async def _async_triggered(self, changed_by: str | None) -> None:
        self._cancel_timer()
        trigger_time = self._opt(CONF_TRIGGER_TIME, DEFAULT_TRIGGER_TIME)
        if trigger_time > 0:
            async def _end(_now: datetime) -> None:
                self._timer = None
                self._timer_ends = None
                await self._async_set(
                    self._armed_state or AlarmControlPanelState.DISARMED
                )

            self._start_timer(trigger_time, _end)
        await self._async_set(AlarmControlPanelState.TRIGGERED, changed_by)

    # --------------------------------------------------- keypad requests
    async def _async_handle_request(self, request: KeypadRequest) -> None:
        who = request.user or "Keypad"
        if request.type == TYPE_EMERGENCY:
            if self.keypad.options.get(CONF_EMERGENCY_TRIGGERS, True):
                await self._async_trigger(True, f"{who} (emergency)")
            return
        # Panel mode always has a code list (the options flow enforces it).
        if not request.authorised or (
            request.code_valid is None and request.type == TYPE_DISARM
        ):
            await request.async_respond("invalid_code")
            await self.keypad.async_push_panel_status()
            return
        if request.type == TYPE_DISARM:
            if self._state == AlarmControlPanelState.DISARMED:
                await request.async_respond("already_disarmed")
                await self.keypad.async_push_panel_status()
                return
            await request.async_respond("disarm")
            await self._async_disarm(who)
            return
        target = ARMED_FOR_TYPE[request.type]
        await request.async_respond(TYPE_TO_Z2M_ARM[request.type])
        if self._state == target or (
            self._state == AlarmControlPanelState.ARMING and self._next_state == target
        ):
            await self.keypad.async_push_panel_status()
            return
        await self._async_arm(target, who)

    # ------------------------------------------------------ UI services
    def _validate(self, code: str | None, arming: bool) -> str | None:
        if arming and not self.code_arm_required:
            return self.keypad.check_code(code)[1]
        valid, user = self.keypad.check_code(code)
        if valid is False:
            raise ServiceValidationError(
                translation_domain=DOMAIN, translation_key="invalid_code"
            )
        return user

    async def async_alarm_disarm(self, code: str | None = None) -> None:
        """Disarm from Home Assistant."""
        user = self._validate(code, arming=False)
        await self._async_disarm(user or "Home Assistant")

    async def async_alarm_arm_home(self, code: str | None = None) -> None:
        """Arm home."""
        user = self._validate(code, arming=True)
        await self._async_arm(AlarmControlPanelState.ARMED_HOME, user or "Home Assistant")

    async def async_alarm_arm_away(self, code: str | None = None) -> None:
        """Arm away."""
        user = self._validate(code, arming=True)
        await self._async_arm(AlarmControlPanelState.ARMED_AWAY, user or "Home Assistant")

    async def async_alarm_arm_night(self, code: str | None = None) -> None:
        """Arm night."""
        user = self._validate(code, arming=True)
        await self._async_arm(AlarmControlPanelState.ARMED_NIGHT, user or "Home Assistant")

    async def async_alarm_trigger(self, code: str | None = None) -> None:
        """Trigger (honours the entry delay when armed)."""
        await self._async_trigger(False, "Home Assistant")
