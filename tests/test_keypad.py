"""Tests for the Frient keypad integration."""

from __future__ import annotations

import json
from datetime import timedelta
from unittest.mock import call

import pytest

from homeassistant.core import HomeAssistant
from homeassistant.helpers import device_registry as dr
from homeassistant.setup import async_setup_component
from homeassistant.util import dt as dt_util

from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_capture_events,
    async_fire_mqtt_message,
    async_fire_time_changed,
)

from custom_components.frient_keypad.const import DOMAIN, EVENT_KEYPAD

IEEE = "0x0015bc001b0212ab"
STATE = "zigbee2mqtt/Hall keypad"
SET = "zigbee2mqtt/Hall keypad/set"


async def setup(hass, mqtt_mock, options):
    entry = MockConfigEntry(
        domain=DOMAIN,
        title="Hall keypad",
        unique_id=IEEE,
        data={"base_topic": "zigbee2mqtt", "friendly_name": "Hall keypad", "ieee_address": IEEE},
        options=options,
    )
    entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(entry.entry_id)
    await hass.async_block_till_done()
    mqtt_mock.async_publish.reset_mock()
    return entry


def published(mqtt_mock):
    return [
        (c.args[0], json.loads(c.args[1]))
        for c in mqtt_mock.async_publish.call_args_list
    ]


async def press(hass, action, code=None, tx=10):
    payload = {"action": action, "action_zone": 23, "battery": 90, "tamper": False}
    if action != "emergency":
        payload.update(action_code=code, action_transaction=tx)
    async_fire_mqtt_message(hass, STATE, json.dumps(payload))
    await hass.async_block_till_done()


PANEL = {
    "mode": "panel",
    "codes": "1234:Alice\n9999",
    "arm_requires_code": True,
    "exit_delay": 30,
    "entry_delay": 20,
    "trigger_time": 60,
    "emergency_triggers_alarm": True,
}


async def test_panel_arm_and_disarm(hass: HomeAssistant, mqtt_mock) -> None:
    await setup(hass, mqtt_mock, PANEL)
    events = async_capture_events(hass, EVENT_KEYPAD)
    alarm = "alarm_control_panel.hall_keypad"
    assert hass.states.get(alarm).state == "disarmed"

    await press(hass, "arm_all_zones", "1234", tx=42)
    assert published(mqtt_mock)[:2] == [
        (SET, {"arm_mode": {"transaction": 42, "mode": "arm_all_zones"}}),
        (SET, {"arm_mode": {"mode": "exit_delay", "delay": 30}}),
    ]
    state = hass.states.get(alarm)
    assert state.state == "arming"
    assert state.attributes["changed_by"] == "Alice"
    assert events[-1].data["type"] == "arm_away"
    assert events[-1].data["user"] == "Alice"
    assert events[-1].data["code_valid"] is True
    assert "code" not in events[-1].data  # PIN never put on the bus in panel mode

    mqtt_mock.async_publish.reset_mock()
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=31))
    await hass.async_block_till_done()
    assert hass.states.get(alarm).state == "armed_away"
    assert published(mqtt_mock) == [(SET, {"arm_mode": {"mode": "arm_all_zones"}})]

    # Wrong code: rejected
    mqtt_mock.async_publish.reset_mock()
    await press(hass, "disarm", "0000", tx=43)
    assert published(mqtt_mock)[0] == (
        SET, {"arm_mode": {"transaction": 43, "mode": "invalid_code"}}
    )
    assert hass.states.get(alarm).state == "armed_away"
    assert [e.data["type"] for e in events[-2:]] == ["disarm", "invalid_code"]

    # Duplicate delivery of the same transaction is ignored
    n = len(events)
    await press(hass, "disarm", "0000", tx=43)
    assert len(events) == n

    mqtt_mock.async_publish.reset_mock()
    await press(hass, "disarm", "9999", tx=44)
    assert published(mqtt_mock) == [
        (SET, {"arm_mode": {"transaction": 44, "mode": "disarm"}}),
        (SET, {"arm_mode": {"mode": "disarm"}}),
    ]
    assert hass.states.get(alarm).state == "disarmed"

    mqtt_mock.async_publish.reset_mock()
    await press(hass, "disarm", "9999", tx=45)
    assert published(mqtt_mock)[0] == (
        SET, {"arm_mode": {"transaction": 45, "mode": "already_disarmed"}}
    )


async def test_panel_emergency_and_entry_delay(hass: HomeAssistant, mqtt_mock) -> None:
    await setup(hass, mqtt_mock, {**PANEL, "exit_delay": 0})
    alarm = "alarm_control_panel.hall_keypad"
    await press(hass, "arm_day_zones", "1234")
    assert hass.states.get(alarm).state == "armed_home"

    await hass.services.async_call(
        "alarm_control_panel", "alarm_trigger", {"entity_id": alarm}, blocking=True
    )
    assert hass.states.get(alarm).state == "pending"
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=21))
    await hass.async_block_till_done()
    assert hass.states.get(alarm).state == "triggered"
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=90))
    await hass.async_block_till_done()
    assert hass.states.get(alarm).state == "armed_home"

    await press(hass, "emergency")
    assert hass.states.get(alarm).state == "triggered"
    assert hass.states.get("event.hall_keypad_last_action").attributes["event_type"] == "emergency"


async def test_panel_ui_code_check(hass: HomeAssistant, mqtt_mock) -> None:
    from homeassistant.exceptions import ServiceValidationError

    await setup(hass, mqtt_mock, PANEL)
    alarm = "alarm_control_panel.hall_keypad"
    with pytest.raises(ServiceValidationError):
        await hass.services.async_call(
            "alarm_control_panel", "alarm_arm_night",
            {"entity_id": alarm, "code": "1"}, blocking=True,
        )
    await hass.services.async_call(
        "alarm_control_panel", "alarm_arm_night",
        {"entity_id": alarm, "code": "1234"}, blocking=True,
    )
    assert hass.states.get(alarm).state == "arming"
    assert published(mqtt_mock)[-1] == (SET, {"arm_mode": {"mode": "exit_delay", "delay": 30}})


async def test_events_mode_and_sensors(hass: HomeAssistant, mqtt_mock) -> None:
    await setup(hass, mqtt_mock, {"mode": "events", "codes": "", "arm_requires_code": True})
    events = async_capture_events(hass, EVENT_KEYPAD)
    assert hass.states.get("alarm_control_panel.hall_keypad") is None

    await press(hass, "arm_night_zones", "5555", tx=7)
    assert mqtt_mock.async_publish.call_count == 0  # automations answer
    assert events[-1].data["type"] == "arm_night"
    assert events[-1].data["code"] == "5555"
    assert events[-1].data["transaction"] == 7
    assert events[-1].data["code_valid"] is None

    assert hass.states.get("sensor.hall_keypad_battery").state == "90"
    assert hass.states.get("binary_sensor.hall_keypad_tamper").state == "off"

    async_fire_mqtt_message(hass, STATE, json.dumps({"tamper": True, "battery_low": False, "voltage": 3900}))
    await hass.async_block_till_done()
    assert events[-1].data["type"] == "tamper"
    assert hass.states.get("binary_sensor.hall_keypad_tamper").state == "on"
    assert hass.states.get("sensor.hall_keypad_voltage").state == "3900"

    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, IEEE)})
    await hass.services.async_call(
        DOMAIN, "respond",
        {"device_id": device.id, "transaction": 7, "mode": "arm_night_zones"},
        blocking=True,
    )
    await hass.services.async_call(
        DOMAIN, "set_panel_status",
        {"device_id": device.id, "mode": "exit_delay", "delay": 15},
        blocking=True,
    )
    assert published(mqtt_mock) == [
        (SET, {"arm_mode": {"transaction": 7, "mode": "arm_night_zones"}}),
        (SET, {"arm_mode": {"mode": "exit_delay", "delay": 15}}),
    ]


async def test_device_trigger(hass: HomeAssistant, mqtt_mock) -> None:
    await setup(hass, mqtt_mock, PANEL)
    device = dr.async_get(hass).async_get_device(identifiers={(DOMAIN, IEEE)})
    calls = []
    hass.services.async_register("test", "record", lambda c: calls.append(c.data))
    assert await async_setup_component(
        hass,
        "automation",
        {
            "automation": [
                {
                    "trigger": {
                        "platform": "device", "domain": DOMAIN, "device_id": device.id,
                        "type": "disarm", "valid_code_only": True, "user": "Alice",
                    },
                    "action": {"service": "test.record", "data": {"t": "disarm_alice"}},
                },
                {
                    "trigger": {
                        "platform": "device", "domain": DOMAIN, "device_id": device.id,
                        "type": "invalid_code",
                    },
                    "action": {"service": "test.record", "data": {"t": "bad"}},
                },
            ]
        },
    )
    await hass.async_block_till_done()
    await press(hass, "disarm", "9999", tx=1)  # valid but not Alice
    await press(hass, "disarm", "1111", tx=2)  # invalid
    await press(hass, "disarm", "1234", tx=3)  # Alice
    await hass.async_block_till_done()
    assert [c["t"] for c in calls] == ["bad", "disarm_alice"]

    from homeassistant.components.device_automation import DeviceAutomationType
    from pytest_homeassistant_custom_component.common import async_get_device_automations

    triggers = await async_get_device_automations(
        hass, DeviceAutomationType.TRIGGER, device.id
    )
    types = {t["type"] for t in triggers if t["domain"] == DOMAIN}
    assert {"arm_away", "arm_home", "arm_night", "disarm", "emergency", "invalid_code", "tamper"} <= types


async def test_mirror_mode(hass: HomeAssistant, mqtt_mock) -> None:
    assert await async_setup_component(
        hass, "alarm_control_panel",
        {"alarm_control_panel": {"platform": "manual", "name": "House", "code": "4321",
                                  "arming_time": 0, "delay_time": 0}},
    )
    await hass.async_block_till_done()
    await setup(hass, mqtt_mock, {
        "mode": "mirror", "target_entity": "alarm_control_panel.house", "codes": "",
        "arm_requires_code": True, "exit_delay": 10, "entry_delay": 5, "emergency_triggers_alarm": True,
    })
    await press(hass, "arm_all_zones", "0000", tx=5)
    assert published(mqtt_mock)[0] == (SET, {"arm_mode": {"transaction": 5, "mode": "invalid_code"}})
    assert hass.states.get("alarm_control_panel.house").state == "disarmed"

    mqtt_mock.async_publish.reset_mock()
    await press(hass, "arm_all_zones", "4321", tx=6)
    await hass.async_block_till_done()
    assert hass.states.get("alarm_control_panel.house").state == "armed_away"
    pubs = published(mqtt_mock)
    assert (SET, {"arm_mode": {"transaction": 6, "mode": "arm_all_zones"}}) in pubs
    assert pubs[-1] == (SET, {"arm_mode": {"mode": "arm_all_zones"}})


async def test_config_flow_discovers_keypad(hass: HomeAssistant, mqtt_mock) -> None:
    from homeassistant import config_entries

    devices = [
        {"ieee_address": "0x1", "friendly_name": "Bulb", "definition": {"model": "LED1545G12"}},
        {"ieee_address": IEEE, "friendly_name": "Hall keypad", "model_id": "KEYZB-110",
         "definition": {"model": "KEYZB-110"}},
    ]
    from unittest.mock import patch
    from custom_components.frient_keypad.keypad import is_supported_model

    assert [d["friendly_name"] for d in devices if is_supported_model(d)] == ["Hall keypad"]
    result = await hass.config_entries.flow.async_init(DOMAIN, context={"source": config_entries.SOURCE_USER})
    assert result["step_id"] == "user"
    with patch(
        "custom_components.frient_keypad.config_flow.async_discover_keypads",
        return_value=[devices[1]],
    ):
        result = await hass.config_entries.flow.async_configure(result["flow_id"], {"base_topic": "zigbee2mqtt"})
    assert result["step_id"] == "device"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"ieee_address": IEEE})
    assert result["step_id"] == "mode"
    result = await hass.config_entries.flow.async_configure(result["flow_id"], {"mode": "panel"})
    assert result["step_id"] == "settings"
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"codes": "", "arm_requires_code": True, "exit_delay": 30,
                            "emergency_triggers_alarm": True, "entry_delay": 30, "trigger_time": 180}
    )
    assert result["errors"] == {"codes": "codes_required"}
    result = await hass.config_entries.flow.async_configure(
        result["flow_id"], {"codes": "1234:Alice, 4444", "arm_requires_code": True, "exit_delay": 30,
                            "emergency_triggers_alarm": True, "entry_delay": 30, "trigger_time": 180}
    )
    assert result["type"] == "create_entry"
    assert result["data"]["friendly_name"] == "Hall keypad"
    assert result["options"]["codes"] == "1234:Alice\n4444"


async def test_skips_entities_zigbee2mqtt_already_has(hass: HomeAssistant, mqtt_mock) -> None:
    from homeassistant.helpers import entity_registry as er

    reg = er.async_get(hass)
    reg.async_get_or_create("sensor", "mqtt", f"{IEEE}_battery_zigbee2mqtt", suggested_object_id="z2m_battery")
    reg.async_get_or_create("binary_sensor", "mqtt", f"{IEEE}_tamper_zigbee2mqtt", suggested_object_id="z2m_tamper")
    await setup(hass, mqtt_mock, {"mode": "events", "codes": "", "arm_requires_code": True})
    assert reg.async_get_entity_id("sensor", DOMAIN, f"{IEEE}_battery") is None
    assert reg.async_get_entity_id("binary_sensor", DOMAIN, f"{IEEE}_tamper") is None
    assert reg.async_get_entity_id("sensor", DOMAIN, f"{IEEE}_voltage") is not None
    assert reg.async_get_entity_id("event", DOMAIN, f"{IEEE}_event") is not None
