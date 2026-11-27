"""Zigbee2MQTT link to a Frient Intelligent Keypad (KEPZB-110 / KEYZB-110).

The keypad is a ZCL IAS ACE client. It never sends single key presses: it
buffers the PIN (or RFID tag) and sends it together with the button that was
pressed. Zigbee2MQTT publishes that as

    {"action": "arm_all_zones", "action_code": "1234",
     "action_zone": 23, "action_transaction": 99}

The keypad then waits a few seconds for an "arm response" carrying the same
transaction number, and shows the panel status that the server sends next.
This module turns those payloads into Home Assistant events and sends the
replies.
"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import json
import logging
import time
from typing import Any

from homeassistant.components import mqtt
from homeassistant.config_entries import ConfigEntry
from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.dispatcher import async_dispatcher_send

from .const import (
    ATTR_ACTION,
    ATTR_CODE,
    ATTR_CODE_VALID,
    ATTR_REQUESTED,
    ATTR_TRANSACTION,
    ATTR_TYPE,
    ATTR_USER,
    ATTR_ZONE,
    CONF_ARM_REQUIRES_CODE,
    CONF_BASE_TOPIC,
    CONF_CODES,
    CONF_FRIENDLY_NAME,
    CONF_IEEE,
    CONF_MODE,
    DOMAIN,
    EVENT_KEYPAD,
    MODE_EVENTS,
    PANEL_MODES,
    RESPONSE_MODES,
    SIGNAL_ACTION,
    SIGNAL_STATE,
    SUPPORTED_MODELS,
    TYPE_BATTERY_LOW,
    TYPE_BATTERY_OK,
    TYPE_DISARM,
    TYPE_EMERGENCY,
    TYPE_INVALID_CODE,
    TYPE_TAMPER,
    TYPE_TAMPER_CLEARED,
    Z2M_ACTION_TO_TYPE,
)

_LOGGER = logging.getLogger(__name__)

# Zigbee2MQTT may deliver the same arm command twice (retries); ignore repeats
# of the same action + transaction inside this window.
DUPLICATE_WINDOW = 3.0

RequestHandler = Callable[["KeypadRequest"], Awaitable[None]]


def parse_codes(raw: str | list[str] | None) -> dict[str, str | None]:
    """Parse the codes option into {code: user name or None}.

    Accepts one entry per line or comma separated, each either `1234` or
    `1234:Name` (or `1234=Name`). RFID tags work the same way.
    """
    if not raw:
        return {}
    if isinstance(raw, list):
        items = raw
    else:
        items = raw.replace(",", "\n").splitlines()
    codes: dict[str, str | None] = {}
    for item in items:
        item = item.strip()
        if not item:
            continue
        for sep in (":", "="):
            if sep in item:
                code, user = item.split(sep, 1)
                codes[code.strip()] = user.strip() or None
                break
        else:
            codes[item] = None
    return codes


class KeypadRequest:
    """An arm/disarm/emergency request sent from the keypad."""

    def __init__(
        self,
        keypad: FrientKeypad,
        type_: str,
        action: str,
        code: str | None,
        code_valid: bool | None,
        user: str | None,
        zone: Any,
        transaction: int | None,
    ) -> None:
        """Initialise the request."""
        self.keypad = keypad
        self.type = type_
        self.action = action
        self.code = code
        self.code_valid = code_valid
        self.user = user
        self.zone = zone
        self.transaction = transaction
        self.responded = False

    @property
    def authorised(self) -> bool:
        """Whether the request passes the configured code rules."""
        return self.keypad.request_authorised(self.type, self.code_valid)

    async def async_respond(self, mode: str) -> None:
        """Answer the keypad for this request (once)."""
        if self.responded or self.transaction is None:
            return
        self.responded = True
        await self.keypad.async_respond(self.transaction, mode)


class FrientKeypad:
    """Runtime object for one keypad, stored in entry.runtime_data."""

    def __init__(self, hass: HomeAssistant, entry: ConfigEntry) -> None:
        """Initialise from the config entry."""
        self.hass = hass
        self.entry = entry
        self.base_topic: str = entry.data[CONF_BASE_TOPIC].rstrip("/")
        self.friendly_name: str = entry.data[CONF_FRIENDLY_NAME]
        self.ieee: str | None = entry.data.get(CONF_IEEE)
        self.state: dict[str, Any] = {}
        self.available = False
        self.request_handler: RequestHandler | None = None
        self.panel_status_provider: Callable[[], tuple[str, int | None] | None] | None = None
        self.device_id: str | None = None
        self._unsubs: list[CALLBACK_TYPE] = []
        self._device_unsub: CALLBACK_TYPE | None = None
        self._last_action: tuple[str, Any, float] | None = None
        self.last_panel_status: tuple[str, int | None] | None = None
        self.model: str | None = None
        self.sw_version: str | None = None

    # ------------------------------------------------------------------ config
    @property
    def options(self) -> dict[str, Any]:
        """Return the entry options."""
        return dict(self.entry.options)

    @property
    def mode(self) -> str:
        """Operating mode (panel / mirror / events)."""
        return self.options.get(CONF_MODE, MODE_EVENTS)

    @property
    def codes(self) -> dict[str, str | None]:
        """Configured codes / RFID tags."""
        return parse_codes(self.options.get(CONF_CODES))

    @property
    def arm_requires_code(self) -> bool:
        """Whether arming needs a valid code."""
        return bool(self.options.get(CONF_ARM_REQUIRES_CODE, True))

    @property
    def unique_id(self) -> str:
        """Stable id for entities and devices."""
        return self.ieee or f"{self.base_topic}/{self.friendly_name}"

    @property
    def state_topic(self) -> str:
        """Zigbee2MQTT state topic of the keypad."""
        return f"{self.base_topic}/{self.friendly_name}"

    @property
    def device_info(self) -> DeviceInfo:
        """Device registry info.

        The second identifier is the one Zigbee2MQTT uses for its own MQTT
        discovery, so our entities and device triggers land on the same device
        page as the Zigbee2MQTT entities when discovery is enabled.
        """
        identifiers = {(DOMAIN, self.unique_id)}
        if self.ieee:
            identifiers.add(("mqtt", f"zigbee2mqtt_{self.ieee}"))
        return DeviceInfo(
            identifiers=identifiers,
            manufacturer="Frient",
            model="Intelligent Keypad",
            model_id=self.model or "KEPZB-110",
            name=self.friendly_name,
            sw_version=self.sw_version,
        )

    def check_code(self, code: str | None) -> tuple[bool | None, str | None]:
        """Return (code_valid, user). code_valid is None if no codes are set."""
        codes = self.codes
        if not codes:
            return None, None
        if code is not None and str(code) in codes:
            return True, codes[str(code)]
        return False, None

    def request_authorised(self, type_: str, code_valid: bool | None) -> bool:
        """Apply the code rules to a request type."""
        if type_ == TYPE_EMERGENCY:
            return True
        if code_valid is None:
            # No codes configured: whoever handles the request decides.
            return True
        if type_ != TYPE_DISARM and not self.arm_requires_code:
            return True
        return code_valid

    # --------------------------------------------------------------- lifecycle
    async def async_start(self) -> None:
        """Subscribe to Zigbee2MQTT topics."""
        self._unsubs.append(
            await mqtt.async_subscribe(
                self.hass, self.state_topic, self._handle_state_message
            )
        )
        self._unsubs.append(
            await mqtt.async_subscribe(
                self.hass,
                f"{self.state_topic}/availability",
                self._handle_availability_message,
            )
        )
        self._unsubs.append(
            await mqtt.async_subscribe(
                self.hass,
                f"{self.base_topic}/bridge/devices",
                self._handle_devices_message,
            )
        )
        self._unsubs.append(
            await mqtt.async_subscribe(
                self.hass,
                f"{self.base_topic}/bridge/state",
                self._handle_bridge_state_message,
            )
        )

    @callback
    def async_stop(self) -> None:
        """Unsubscribe everything."""
        while self._unsubs:
            self._unsubs.pop()()

    async def _async_resubscribe_state(self) -> None:
        """Follow a rename in Zigbee2MQTT."""
        self.async_stop()
        await self.async_start()

    # ---------------------------------------------------------------- incoming
    @callback
    def _handle_devices_message(self, msg: mqtt.ReceiveMessage) -> None:
        """Track friendly name, model and firmware from bridge/devices."""
        try:
            devices = json.loads(msg.payload)
        except (ValueError, TypeError):
            return
        if not isinstance(devices, list):
            return
        for dev in devices:
            if not isinstance(dev, dict):
                continue
            if self.ieee and dev.get("ieee_address") != self.ieee:
                continue
            if not self.ieee and dev.get("friendly_name") != self.friendly_name:
                continue
            definition = dev.get("definition") or {}
            self.model = definition.get("model") or self.model
            self.sw_version = dev.get("software_build_id") or self.sw_version
            new_name = dev.get("friendly_name")
            if new_name and new_name != self.friendly_name:
                _LOGGER.info(
                    "Keypad renamed in Zigbee2MQTT from %s to %s",
                    self.friendly_name,
                    new_name,
                )
                self.friendly_name = new_name
                self.hass.config_entries.async_update_entry(
                    self.entry,
                    data={**self.entry.data, CONF_FRIENDLY_NAME: new_name},
                )
                self.hass.async_create_task(self._async_resubscribe_state())
            break

    @callback
    def _handle_bridge_state_message(self, msg: mqtt.ReceiveMessage) -> None:
        """Re-send the panel status when Zigbee2MQTT (re)starts.

        Zigbee2MQTT answers the keypad's "get panel status" polls from memory,
        and that memory is empty after a restart.
        """
        payload = msg.payload
        try:
            data = json.loads(payload)
            state = data.get("state") if isinstance(data, dict) else data
        except (ValueError, TypeError):
            state = payload
        if state == "online":
            self.hass.async_create_task(self.async_push_panel_status())

    @callback
    def _handle_availability_message(self, msg: mqtt.ReceiveMessage) -> None:
        payload = msg.payload
        try:
            data = json.loads(payload)
            state = data.get("state") if isinstance(data, dict) else data
        except (ValueError, TypeError):
            state = payload
        self.available = state == "online"
        async_dispatcher_send(self.hass, SIGNAL_STATE.format(self.entry.entry_id))

    @callback
    def _handle_state_message(self, msg: mqtt.ReceiveMessage) -> None:
        try:
            payload = json.loads(msg.payload)
        except (ValueError, TypeError):
            return
        if not isinstance(payload, dict):
            return
        self.hass.async_create_task(self.async_process_payload(payload))

    async def async_process_payload(self, payload: dict[str, Any]) -> None:
        """Process one Zigbee2MQTT state payload."""
        previous = self.state
        self.state = {**previous, **payload}
        self.state.pop("action", None)
        self.available = True

        # Binary status changes become events too (but not on first sight).
        for key, on_type, off_type in (
            ("tamper", TYPE_TAMPER, TYPE_TAMPER_CLEARED),
            ("battery_low", TYPE_BATTERY_LOW, TYPE_BATTERY_OK),
        ):
            if key in payload and key in previous and payload[key] != previous[key]:
                self._fire(on_type if payload[key] else off_type, {})

        async_dispatcher_send(self.hass, SIGNAL_STATE.format(self.entry.entry_id))

        action = payload.get("action")
        if not action or not isinstance(action, str):
            return
        await self._async_handle_action(action, payload)

    async def _async_handle_action(self, action: str, payload: dict[str, Any]) -> None:
        type_ = Z2M_ACTION_TO_TYPE.get(action)
        if type_ is None:
            _LOGGER.debug("Ignoring unknown keypad action %s", action)
            return
        transaction = payload.get("action_transaction")
        now = time.monotonic()
        if self._last_action is not None:
            last_action, last_tx, last_time = self._last_action
            if (
                last_action == action
                and last_tx == transaction
                and now - last_time < DUPLICATE_WINDOW
            ):
                return
        self._last_action = (action, transaction, now)

        if type_ == TYPE_EMERGENCY:
            code = None
            code_valid, user = None, None
            transaction = None
        else:
            raw_code = payload.get("action_code")
            code = None if raw_code is None else str(raw_code)
            code_valid, user = self.check_code(code)

        request = KeypadRequest(
            self,
            type_,
            action,
            code,
            code_valid,
            user,
            payload.get("action_zone"),
            transaction if isinstance(transaction, int) else None,
        )

        data = {
            ATTR_ACTION: action,
            ATTR_CODE_VALID: code_valid,
            ATTR_USER: user,
            ATTR_ZONE: request.zone,
            ATTR_TRANSACTION: request.transaction,
        }
        if self.mode == MODE_EVENTS or not self.codes:
            # Automations need the code to validate it themselves.
            data[ATTR_CODE] = code
        self._fire(type_, data)
        if not request.authorised:
            self._fire(TYPE_INVALID_CODE, {**data, ATTR_REQUESTED: type_})

        if self.request_handler is not None:
            await self.request_handler(request)

    @callback
    def _fire(self, type_: str, data: dict[str, Any]) -> None:
        event_data = {
            "device_id": self.device_id,
            "entry_id": self.entry.entry_id,
            "name": self.friendly_name,
            ATTR_TYPE: type_,
            **data,
        }
        self.hass.bus.async_fire(EVENT_KEYPAD, event_data)
        async_dispatcher_send(
            self.hass, SIGNAL_ACTION.format(self.entry.entry_id), type_, event_data
        )

    # ---------------------------------------------------------------- outgoing
    async def _async_set(self, payload: dict[str, Any]) -> None:
        await mqtt.async_publish(
            self.hass, f"{self.state_topic}/set", json.dumps(payload)
        )

    async def async_respond(self, transaction: int, mode: str) -> None:
        """Answer an arm request (ZCL arm response)."""
        if mode not in RESPONSE_MODES:
            raise ValueError(f"Invalid response mode {mode}")
        await self._async_set(
            {"arm_mode": {"transaction": int(transaction), "mode": mode}}
        )

    async def async_set_panel_status(self, mode: str, delay: int | None = None) -> None:
        """Set the panel status shown by the keypad."""
        if mode not in PANEL_MODES:
            raise ValueError(f"Invalid panel mode {mode}")
        arm_mode: dict[str, Any] = {"mode": mode}
        if delay is not None and mode in ("exit_delay", "entry_delay"):
            arm_mode["delay"] = max(0, min(255, int(delay)))
        self.last_panel_status = (mode, delay)
        await self._async_set({"arm_mode": arm_mode})

    async def async_push_panel_status(self) -> None:
        """Send the current panel status again (e.g. after a Z2M restart)."""
        status = None
        if self.panel_status_provider is not None:
            status = self.panel_status_provider()
        elif self.last_panel_status is not None:
            status = self.last_panel_status
        if status is not None:
            try:
                await self.async_set_panel_status(*status)
            except Exception:  # noqa: BLE001 - MQTT may not be ready
                _LOGGER.debug("Could not push panel status", exc_info=True)


def ha_state_to_panel(state: str | None) -> str | None:
    """Map an alarm_control_panel state to the keypad panel status."""
    return {
        "disarmed": "disarm",
        "armed_home": "arm_day_zones",
        "armed_custom_bypass": "arm_day_zones",
        "armed_night": "arm_night_zones",
        "armed_away": "arm_all_zones",
        "armed_vacation": "arm_all_zones",
        "arming": "exit_delay",
        "pending": "entry_delay",
        "triggered": "in_alarm",
    }.get(state or "")


def register_device(hass: HomeAssistant, keypad: FrientKeypad) -> str:
    """Create/attach the device and remember its id."""
    device = dr.async_get(hass).async_get_or_create(
        config_entry_id=keypad.entry.entry_id, **keypad.device_info
    )
    keypad.device_id = device.id
    return device.id


def is_supported_model(dev: dict[str, Any]) -> bool:
    """Whether a bridge/devices entry is a Frient keypad."""
    definition = dev.get("definition") or {}
    candidates = {dev.get("model_id"), definition.get("model")}
    for white in definition.get("white_label") or []:
        if isinstance(white, dict):
            candidates.add(white.get("model"))
    return any(c in SUPPORTED_MODELS for c in candidates if c)



def provided_by_zigbee2mqtt(hass: HomeAssistant, keypad: FrientKeypad, key: str) -> bool:
    """Whether Zigbee2MQTT discovery already created an entity for this value."""
    if not keypad.ieee:
        return False
    return (
        er.async_get(hass).async_get_entity_id(
            _platform_for(key),
            "mqtt",
            f"{keypad.ieee}_{key}_zigbee2mqtt",
        )
        is not None
    )


def _platform_for(key: str) -> str:
    return "binary_sensor" if key in ("tamper", "battery_low") else "sensor"
