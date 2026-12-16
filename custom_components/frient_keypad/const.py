"""Constants for the Frient Intelligent Keypad integration.

Fixed names and values shared by the other files: option names, the three
modes, default delays, event names, and the translation tables between
Zigbee2MQTT's wording (arm_all_zones ...) and the plainer names used in
events and triggers (arm_away ...).
"""

from __future__ import annotations

from typing import Final

DOMAIN: Final = "frient_keypad"

# Zigbee2MQTT model ids for the keypad (Develco OEM model and Frient white label).
SUPPORTED_MODELS: Final = ("KEYZB-110", "KEPZB-110")

# Config entry data
CONF_BASE_TOPIC: Final = "base_topic"
CONF_FRIENDLY_NAME: Final = "friendly_name"
CONF_IEEE: Final = "ieee_address"

# Options
CONF_MODE: Final = "mode"
CONF_CODES: Final = "codes"
CONF_ARM_REQUIRES_CODE: Final = "arm_requires_code"
CONF_EXIT_DELAY: Final = "exit_delay"
CONF_ENTRY_DELAY: Final = "entry_delay"
CONF_TRIGGER_TIME: Final = "trigger_time"
CONF_EMERGENCY_TRIGGERS: Final = "emergency_triggers_alarm"
CONF_TARGET_ENTITY: Final = "target_entity"

MODE_PANEL: Final = "panel"
MODE_MIRROR: Final = "mirror"
MODE_EVENTS: Final = "events"
MODES: Final = (MODE_PANEL, MODE_MIRROR, MODE_EVENTS)

DEFAULT_BASE_TOPIC: Final = "zigbee2mqtt"
DEFAULT_EXIT_DELAY: Final = 30
DEFAULT_ENTRY_DELAY: Final = 30
DEFAULT_TRIGGER_TIME: Final = 180

# Home Assistant bus event fired for every keypad action.
EVENT_KEYPAD: Final = f"{DOMAIN}_event"

# Normalised event / trigger types.
TYPE_ARM_AWAY: Final = "arm_away"
TYPE_ARM_HOME: Final = "arm_home"
TYPE_ARM_NIGHT: Final = "arm_night"
TYPE_DISARM: Final = "disarm"
TYPE_EMERGENCY: Final = "emergency"
TYPE_INVALID_CODE: Final = "invalid_code"
TYPE_TAMPER: Final = "tamper"
TYPE_TAMPER_CLEARED: Final = "tamper_cleared"
TYPE_BATTERY_LOW: Final = "battery_low"
TYPE_BATTERY_OK: Final = "battery_ok"

KEYPRESS_TYPES: Final = (
    TYPE_ARM_AWAY,
    TYPE_ARM_HOME,
    TYPE_ARM_NIGHT,
    TYPE_DISARM,
    TYPE_EMERGENCY,
)
ALL_EVENT_TYPES: Final = (
    *KEYPRESS_TYPES,
    TYPE_INVALID_CODE,
    TYPE_TAMPER,
    TYPE_TAMPER_CLEARED,
    TYPE_BATTERY_LOW,
    TYPE_BATTERY_OK,
)

# Zigbee2MQTT "action" values (ZCL IAS ACE arm modes) -> normalised type.
Z2M_ACTION_TO_TYPE: Final = {
    "arm_all_zones": TYPE_ARM_AWAY,
    "arm_day_zones": TYPE_ARM_HOME,
    "arm_night_zones": TYPE_ARM_NIGHT,
    "disarm": TYPE_DISARM,
    "emergency": TYPE_EMERGENCY,
}
TYPE_TO_Z2M_ARM: Final = {
    TYPE_ARM_AWAY: "arm_all_zones",
    TYPE_ARM_HOME: "arm_day_zones",
    TYPE_ARM_NIGHT: "arm_night_zones",
    TYPE_DISARM: "disarm",
}

# Answers the keypad accepts for an arm request (ZCL ArmNotification).
RESPONSE_MODES: Final = (
    "disarm",
    "arm_day_zones",
    "arm_night_zones",
    "arm_all_zones",
    "invalid_code",
    "not_ready",
    "already_disarmed",
)
# Panel states the keypad can display (ZCL PanelStatus).
PANEL_MODES: Final = (
    "disarm",
    "arm_day_zones",
    "arm_night_zones",
    "arm_all_zones",
    "exit_delay",
    "entry_delay",
    "not_ready",
    "in_alarm",
    "arming_stay",
    "arming_night",
    "arming_away",
)

# Services
SERVICE_RESPOND: Final = "respond"
SERVICE_SET_PANEL_STATUS: Final = "set_panel_status"
ATTR_TRANSACTION: Final = "transaction"
ATTR_MODE: Final = "mode"
ATTR_DELAY: Final = "delay"

# Event data keys
ATTR_TYPE: Final = "type"
ATTR_ACTION: Final = "action"
ATTR_CODE: Final = "code"
ATTR_CODE_VALID: Final = "code_valid"
ATTR_USER: Final = "user"
ATTR_ZONE: Final = "zone"
ATTR_REQUESTED: Final = "requested"

SIGNAL_STATE: Final = f"{DOMAIN}_state_{{}}"
SIGNAL_ACTION: Final = f"{DOMAIN}_action_{{}}"
