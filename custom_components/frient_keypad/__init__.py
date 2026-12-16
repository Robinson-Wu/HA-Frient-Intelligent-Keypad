"""Frient Intelligent Keypad (KEPZB-110) via Zigbee2MQTT.

Start here. This file is what Home Assistant loads first.

- async_setup() runs once when Home Assistant starts and registers the two
  actions (services) other automations can call:
    frient_keypad.respond           answer a keypad request (events-only mode)
    frient_keypad.set_panel_status  change what the keypad shows / beeps
- async_setup_entry() runs once per keypad you added. It waits for MQTT,
  creates the FrientKeypad object (keypad.py) that talks to Zigbee2MQTT,
  starts the "control an existing alarm panel" bridge (mirror.py) if that mode
  was chosen, and then creates the entities (alarm panel, event, sensors).
- async_unload_entry() undoes that when the keypad is removed or reloaded.

The integration stands on its own: it only needs MQTT and Zigbee2MQTT, and
it knows nothing about any particular alarm system.
"""

from __future__ import annotations

import logging

import voluptuous as vol

from homeassistant.components import mqtt
from homeassistant.config_entries import ConfigEntry, ConfigEntryState
from homeassistant.const import CONF_DEVICE_ID, Platform
from homeassistant.core import HomeAssistant, ServiceCall
from homeassistant.exceptions import ConfigEntryNotReady, ServiceValidationError
from homeassistant.helpers import config_validation as cv, device_registry as dr
from homeassistant.helpers.typing import ConfigType

from .const import (
    ATTR_DELAY,
    ATTR_MODE,
    ATTR_TRANSACTION,
    DOMAIN,
    MODE_MIRROR,
    PANEL_MODES,
    RESPONSE_MODES,
    SERVICE_RESPOND,
    SERVICE_SET_PANEL_STATUS,
)
from .keypad import FrientKeypad, register_device
from .mirror import MirrorBridge

_LOGGER = logging.getLogger(__name__)

PLATFORMS = [
    Platform.ALARM_CONTROL_PANEL,
    Platform.BINARY_SENSOR,
    Platform.EVENT,
    Platform.SENSOR,
]
CONFIG_SCHEMA = cv.config_entry_only_config_schema(DOMAIN)

type FrientKeypadConfigEntry = ConfigEntry[FrientKeypad]

RESPOND_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_DEVICE_ID): cv.string,
        vol.Required(ATTR_TRANSACTION): vol.Coerce(int),
        vol.Required(ATTR_MODE): vol.In(RESPONSE_MODES),
    }
)
PANEL_SCHEMA = vol.Schema(
    {
        vol.Required(CONF_DEVICE_ID): cv.string,
        vol.Required(ATTR_MODE): vol.In(PANEL_MODES),
        vol.Optional(ATTR_DELAY): vol.All(vol.Coerce(int), vol.Range(0, 255)),
    }
)


# Finds the running keypad object for a Home Assistant device id, so an
# action call (which names a device) reaches the right keypad. Raises a
# friendly error if the device is not a loaded Frient keypad.
def _keypad_for_device(hass: HomeAssistant, device_id: str) -> FrientKeypad:
    device = dr.async_get(hass).async_get(device_id)
    if device:
        for entry in hass.config_entries.async_entries(DOMAIN):
            if (
                entry.state is ConfigEntryState.LOADED
                and entry.entry_id in device.config_entries
            ):
                return entry.runtime_data
    raise ServiceValidationError(
        translation_domain=DOMAIN,
        translation_key="unknown_device",
        translation_placeholders={"device_id": device_id},
    )


async def async_setup(hass: HomeAssistant, config: ConfigType) -> bool:
    """Register services."""

    async def respond(call: ServiceCall) -> None:
        # frient_keypad.respond: answer one keypad request by its transaction number.
        keypad = _keypad_for_device(hass, call.data[CONF_DEVICE_ID])
        await keypad.async_respond(call.data[ATTR_TRANSACTION], call.data[ATTR_MODE])

    async def set_panel_status(call: ServiceCall) -> None:
        # frient_keypad.set_panel_status: show a state / countdown on the keypad.
        keypad = _keypad_for_device(hass, call.data[CONF_DEVICE_ID])
        await keypad.async_set_panel_status(
            call.data[ATTR_MODE], call.data.get(ATTR_DELAY)
        )

    hass.services.async_register(DOMAIN, SERVICE_RESPOND, respond, RESPOND_SCHEMA)
    hass.services.async_register(
        DOMAIN, SERVICE_SET_PANEL_STATUS, set_panel_status, PANEL_SCHEMA
    )
    return True


async def async_setup_entry(hass: HomeAssistant, entry: FrientKeypadConfigEntry) -> bool:
    """Set up one keypad."""
    # MQTT must be up first; Home Assistant retries later if it isn't.
    if not await mqtt.async_wait_for_mqtt_client(hass):
        raise ConfigEntryNotReady("MQTT is not available")

    keypad = FrientKeypad(hass, entry)
    entry.runtime_data = keypad
    register_device(hass, keypad)

    # "Control an existing alarm panel" mode: hand keypad requests to that panel.
    mirror: MirrorBridge | None = None
    if keypad.mode == MODE_MIRROR:
        mirror = MirrorBridge(hass, keypad)
        mirror.async_start()
        entry.async_on_unload(mirror.async_stop)

    # Start listening to Zigbee2MQTT, and reload when the options change.
    await keypad.async_start()
    entry.async_on_unload(keypad.async_stop)
    entry.async_on_unload(entry.add_update_listener(_async_reload))

    await hass.config_entries.async_forward_entry_setups(entry, PLATFORMS)
    return True


async def _async_reload(hass: HomeAssistant, entry: FrientKeypadConfigEntry) -> None:
    await hass.config_entries.async_reload(entry.entry_id)


async def async_unload_entry(hass: HomeAssistant, entry: FrientKeypadConfigEntry) -> bool:
    """Unload."""
    return await hass.config_entries.async_unload_platforms(entry, PLATFORMS)
