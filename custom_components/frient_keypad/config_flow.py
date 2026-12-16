"""Config and options flow: the screens you see when adding a keypad.

Adding a keypad (FrientKeypadConfigFlow):
  1. user     - the Zigbee2MQTT base topic (normally "zigbee2mqtt").
  2. device   - pick a keypad from Zigbee2MQTT's device list, or
     manual   - type its Zigbee2MQTT friendly name if none was found.
  3. mode     - built-in alarm panel, control an existing alarm panel, or
                events only.
  4. settings - the settings for that mode (codes, delays, target panel).

"Configure" on an added keypad (FrientKeypadOptionsFlow) repeats steps 3-4.
"""

from __future__ import annotations

import asyncio
import json
from typing import Any

import voluptuous as vol

from homeassistant.components import mqtt
from homeassistant.config_entries import (
    ConfigEntry,
    ConfigFlow,
    ConfigFlowResult,
    OptionsFlow,
)
from homeassistant.core import HomeAssistant, callback
from homeassistant.helpers import selector

from .const import (
    CONF_ARM_REQUIRES_CODE,
    CONF_BASE_TOPIC,
    CONF_CODES,
    CONF_EMERGENCY_TRIGGERS,
    CONF_ENTRY_DELAY,
    CONF_EXIT_DELAY,
    CONF_FRIENDLY_NAME,
    CONF_IEEE,
    CONF_MODE,
    CONF_TARGET_ENTITY,
    CONF_TRIGGER_TIME,
    DEFAULT_BASE_TOPIC,
    DEFAULT_ENTRY_DELAY,
    DEFAULT_EXIT_DELAY,
    DEFAULT_TRIGGER_TIME,
    DOMAIN,
    MODE_EVENTS,
    MODE_MIRROR,
    MODE_PANEL,
    MODES,
)
from .keypad import is_supported_model, parse_codes

DISCOVERY_TIMEOUT = 3
MANUAL = "__manual__"

SECONDS = selector.NumberSelector(
    selector.NumberSelectorConfig(
        min=0, max=255, step=1, mode=selector.NumberSelectorMode.BOX,
        unit_of_measurement="s",
    )
)
LONG_SECONDS = selector.NumberSelector(
    selector.NumberSelectorConfig(
        min=0, max=3600, step=1, mode=selector.NumberSelectorMode.BOX,
        unit_of_measurement="s",
    )
)
CODES = selector.TextSelector(selector.TextSelectorConfig(multiline=True))


async def async_discover_keypads(
    hass: HomeAssistant, base_topic: str
) -> list[dict[str, Any]] | None:
    """Read the retained bridge/devices list. None if nothing arrived."""
    found: asyncio.Future[str] = hass.loop.create_future()

    @callback
    def _msg(msg: mqtt.ReceiveMessage) -> None:
        if not found.done():
            found.set_result(msg.payload)

    unsub = await mqtt.async_subscribe(hass, f"{base_topic}/bridge/devices", _msg)
    try:
        payload = await asyncio.wait_for(found, DISCOVERY_TIMEOUT)
    except TimeoutError:
        return None
    finally:
        unsub()
    try:
        devices = json.loads(payload)
    except (ValueError, TypeError):
        return None
    return [d for d in devices if isinstance(d, dict) and is_supported_model(d)]


def settings_schema(mode: str, current: dict[str, Any]) -> vol.Schema:
    """Schema for the mode-specific settings step."""
    fields: dict[Any, Any] = {}
    if mode == MODE_MIRROR:
        fields[
            vol.Required(
                CONF_TARGET_ENTITY, default=current.get(CONF_TARGET_ENTITY, vol.UNDEFINED)
            )
        ] = selector.EntitySelector(
            selector.EntitySelectorConfig(domain="alarm_control_panel")
        )
    codes_key = vol.Required if mode == MODE_PANEL else vol.Optional
    fields[
        codes_key(
            CONF_CODES,
            description={"suggested_value": current.get(CONF_CODES)},
        )
    ] = CODES
    fields[
        vol.Required(
            CONF_ARM_REQUIRES_CODE, default=current.get(CONF_ARM_REQUIRES_CODE, True)
        )
    ] = selector.BooleanSelector()
    if mode in (MODE_PANEL, MODE_MIRROR):
        fields[
            vol.Required(
                CONF_EXIT_DELAY, default=current.get(CONF_EXIT_DELAY, DEFAULT_EXIT_DELAY)
            )
        ] = SECONDS
        fields[
            vol.Required(
                CONF_EMERGENCY_TRIGGERS,
                default=current.get(CONF_EMERGENCY_TRIGGERS, True),
            )
        ] = selector.BooleanSelector()
    if mode in (MODE_PANEL, MODE_MIRROR):
        fields[
            vol.Required(
                CONF_ENTRY_DELAY,
                default=current.get(CONF_ENTRY_DELAY, DEFAULT_ENTRY_DELAY),
            )
        ] = SECONDS
    if mode == MODE_PANEL:
        fields[
            vol.Required(
                CONF_TRIGGER_TIME,
                default=current.get(CONF_TRIGGER_TIME, DEFAULT_TRIGGER_TIME),
            )
        ] = LONG_SECONDS
    return vol.Schema(fields)


def mode_schema(current: str | None) -> vol.Schema:
    """Schema for the mode step."""
    return vol.Schema(
        {
            vol.Required(CONF_MODE, default=current or MODE_PANEL): selector.SelectSelector(
                selector.SelectSelectorConfig(
                    options=list(MODES), translation_key="mode"
                )
            )
        }
    )


def clean_settings(mode: str, user_input: dict[str, Any]) -> tuple[dict[str, Any], dict[str, str]]:
    """Normalise and validate settings."""
    errors: dict[str, str] = {}
    data = dict(user_input)
    for key in (CONF_EXIT_DELAY, CONF_ENTRY_DELAY, CONF_TRIGGER_TIME):
        if key in data:
            data[key] = int(data[key])
    codes = parse_codes(data.get(CONF_CODES))
    if mode == MODE_PANEL and not codes:
        errors[CONF_CODES] = "codes_required"
    data[CONF_CODES] = "\n".join(
        f"{code}:{user}" if user else code for code, user in codes.items()
    )
    data[CONF_MODE] = mode
    return data, errors


class FrientKeypadConfigFlow(ConfigFlow, domain=DOMAIN):
    """Add a keypad."""

    VERSION = 1

    def __init__(self) -> None:
        """Initialise."""
        self._data: dict[str, Any] = {}
        self._found: list[dict[str, Any]] = []
        self._mode: str = MODE_PANEL

    @staticmethod
    @callback
    def async_get_options_flow(config_entry: ConfigEntry) -> OptionsFlow:
        """Options flow."""
        return FrientKeypadOptionsFlow()

    async def async_step_user(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Ask for the Zigbee2MQTT base topic."""
        errors: dict[str, str] = {}
        if not await mqtt.async_wait_for_mqtt_client(self.hass):
            return self.async_abort(reason="mqtt_not_ready")
        if user_input is not None:
            base = user_input[CONF_BASE_TOPIC].strip().rstrip("/")
            self._data[CONF_BASE_TOPIC] = base
            found = await async_discover_keypads(self.hass, base)
            configured = {
                e.data.get(CONF_IEEE) for e in self._async_current_entries()
            }
            self._found = [
                d for d in (found or []) if d.get("ieee_address") not in configured
            ]
            return await self.async_step_device()
        return self.async_show_form(
            step_id="user",
            data_schema=vol.Schema(
                {vol.Required(CONF_BASE_TOPIC, default=DEFAULT_BASE_TOPIC): str}
            ),
            errors=errors,
        )

    async def async_step_device(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Pick the keypad."""
        if user_input is not None:
            choice = user_input[CONF_IEEE]
            if choice == MANUAL:
                return await self.async_step_manual()
            dev = next(d for d in self._found if d["ieee_address"] == choice)
            self._data[CONF_IEEE] = choice
            self._data[CONF_FRIENDLY_NAME] = dev["friendly_name"]
            await self.async_set_unique_id(choice)
            self._abort_if_unique_id_configured()
            return await self.async_step_mode()
        if not self._found:
            return await self.async_step_manual()
        options = [
            selector.SelectOptionDict(
                value=d["ieee_address"], label=f"{d['friendly_name']} ({d['ieee_address']})"
            )
            for d in self._found
        ]
        options.append(selector.SelectOptionDict(value=MANUAL, label="Enter manually"))
        return self.async_show_form(
            step_id="device",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_IEEE): selector.SelectSelector(
                        selector.SelectSelectorConfig(options=options)
                    )
                }
            ),
        )

    async def async_step_manual(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Enter the Zigbee2MQTT friendly name by hand."""
        if user_input is not None:
            self._data[CONF_FRIENDLY_NAME] = user_input[CONF_FRIENDLY_NAME].strip()
            ieee = (user_input.get(CONF_IEEE) or "").strip().lower() or None
            self._data[CONF_IEEE] = ieee
            await self.async_set_unique_id(
                ieee or f"{self._data[CONF_BASE_TOPIC]}/{self._data[CONF_FRIENDLY_NAME]}"
            )
            self._abort_if_unique_id_configured()
            return await self.async_step_mode()
        return self.async_show_form(
            step_id="manual",
            data_schema=vol.Schema(
                {
                    vol.Required(CONF_FRIENDLY_NAME): str,
                    vol.Optional(CONF_IEEE): str,
                }
            ),
        )

    async def async_step_mode(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose how the keypad should behave."""
        if user_input is not None:
            self._mode = user_input[CONF_MODE]
            return await self.async_step_settings()
        return self.async_show_form(step_id="mode", data_schema=mode_schema(None))

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Mode specific settings."""
        errors: dict[str, str] = {}
        if user_input is not None:
            options, errors = clean_settings(self._mode, user_input)
            if not errors:
                return self.async_create_entry(
                    title=self._data[CONF_FRIENDLY_NAME], data=self._data, options=options
                )
        return self.async_show_form(
            step_id="settings",
            data_schema=settings_schema(self._mode, user_input or {}),
            errors=errors,
            description_placeholders={"mode": self._mode},
        )


class FrientKeypadOptionsFlow(OptionsFlow):
    """Change mode and settings."""

    def __init__(self) -> None:
        """Initialise."""
        self._mode: str = MODE_EVENTS

    async def async_step_init(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Choose the mode."""
        if user_input is not None:
            self._mode = user_input[CONF_MODE]
            return await self.async_step_settings()
        return self.async_show_form(
            step_id="init",
            data_schema=mode_schema(self.config_entry.options.get(CONF_MODE)),
        )

    async def async_step_settings(self, user_input: dict[str, Any] | None = None) -> ConfigFlowResult:
        """Mode specific settings."""
        errors: dict[str, str] = {}
        if user_input is not None:
            options, errors = clean_settings(self._mode, user_input)
            if not errors:
                return self.async_create_entry(data=options)
        return self.async_show_form(
            step_id="settings",
            data_schema=settings_schema(
                self._mode, user_input or dict(self.config_entry.options)
            ),
            errors=errors,
        )
