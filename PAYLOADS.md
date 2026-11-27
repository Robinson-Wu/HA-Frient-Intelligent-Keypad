# Frient Intelligent Keypad: Zigbee2MQTT payload reference

Device: **Frient KEPZB-110** (white label of **Develco KEYZB-110**). Zigbee2MQTT lists it under the Develco model.
Sources: the Zigbee2MQTT device page (`docs/devices/KEYZB-110.md`) and the converter source in
`zigbee-herdsman-converters` (`src/devices/develco.ts`, `fromZigbee.ts`, `toZigbee.ts`, `constants.ts`), read November 2026.

Topics below use the default base topic `zigbee2mqtt` and the friendly name `FRIENDLY_NAME`.

## How the keypad talks

The keypad is a Zigbee **IAS ACE** (Ancillary Control Equipment) client on endpoint 44. Three things matter:

1. **It does not send single key presses.** Digits are buffered on the device. Only when you press a mode button
   (arm away, arm home, arm night, disarm) does it send one Arm command that carries the mode and the PIN.
   An RFID tag held against the reader is sent the same way, as the code.
2. **It expects an answer.** Each Arm command carries a transaction number. The keypad waits for an arm response
   with that transaction number and shows an error if none arrives.
3. **It shows the panel status the server tells it.** After answering, the server sends the new panel status
   (for example exit delay with a countdown, then armed). The keypad also polls the panel status when it wakes up;
   Zigbee2MQTT answers those polls from the last status you sent, kept in memory only.

## Published by Zigbee2MQTT: `zigbee2mqtt/FRIENDLY_NAME`

### Arm / disarm request (mode button pressed after a PIN or RFID tag)

```json
{
  "action": "arm_all_zones",
  "action_code": "1234",
  "action_zone": 23,
  "action_transaction": 99,
  "battery": 100,
  "voltage": 4100,
  "tamper": false,
  "battery_low": false,
  "linkquality": 120
}
```

| Field | Type | Meaning |
|---|---|---|
| `action` | enum | Which mode button was pressed (table below). Only present on the message that carries the press. |
| `action_code` | string | PIN typed before the button, or the RFID tag id. May be empty if no code was entered. |
| `action_zone` | number | Zone id from the ZCL Arm command. The keypad sends 23 by default. |
| `action_transaction` | number (0 to 255) | ZCL transaction sequence number. Must be echoed in the answer. |

`action` values from a keypad press:

| `action` | Button | ZCL arm mode |
|---|---|---|
| `disarm` | Disarm | 0 |
| `arm_day_zones` | Arm home (partial / day) | 1 |
| `arm_night_zones` | Arm night | 2 |
| `arm_all_zones` | Arm away (all zones) | 3 |

Zigbee2MQTT's exposes list also includes `exit_delay`. That is ZCL arm mode 4, which is not a valid Arm command value,
so the keypad is not expected to send it.

Note: Zigbee2MQTT caches `action_code`, `action_zone` and `action_transaction`, so they reappear in later state
messages (for example a battery report). Only treat a message as a press when `action` is present and non-empty.

### Emergency (panic) button

```json
{ "action": "emergency" }
```

This is the ZCL IAS ACE Emergency command. It carries no code and no transaction, and needs no answer.

### Tamper and battery (IAS Zone status)

```json
{ "tamper": true, "battery_low": false }
```

| Field | Type | Source |
|---|---|---|
| `tamper` | bool | IAS Zone status bit 2. True while the tamper switch is open (keypad removed from its mount). |
| `battery_low` | bool | IAS Zone status bit 3. |
| `battery` | number, % | Calculated from voltage, 3000 mV = 0 %, 4200 mV = 100 %. |
| `voltage` | number, mV | genPowerCfg battery voltage, reported by the device. |
| `linkquality` | number | Added by Zigbee2MQTT to every message. |

Readable on request (the keypad sleeps, so the answer may only come when it wakes):
publish `{"battery": ""}` or `{"voltage": ""}` to `zigbee2mqtt/FRIENDLY_NAME/get`.

### Not published

* The keypad's "get panel status" polls are answered by Zigbee2MQTT itself and never published.
* Individual digit presses are not transmitted by the device at all.

## Sent to the keypad: `zigbee2mqtt/FRIENDLY_NAME/set`

All commands use the `arm_mode` key. With a `transaction` it is an **arm response**; without one it is a
**panel status change**.

### 1. Answer a keypad request (arm response)

```json
{ "arm_mode": { "transaction": 99, "mode": "arm_all_zones" } }
```

| `mode` | Meaning shown on the keypad |
|---|---|
| `disarm` | Disarm accepted |
| `arm_day_zones` | Arm home accepted |
| `arm_night_zones` | Arm night accepted |
| `arm_all_zones` | Arm away accepted |
| `invalid_code` | Wrong code or tag |
| `not_ready` | Cannot arm (for example a door is open) |
| `already_disarmed` | Disarm requested while already disarmed |

Sending a response does **not** change the stored panel status. Follow it with a panel status change.

### 2. Set the panel status

```json
{ "arm_mode": { "mode": "exit_delay", "delay": 30 } }
```

| `mode` | Meaning |
|---|---|
| `disarm` | Disarmed |
| `arm_day_zones` | Armed home |
| `arm_night_zones` | Armed night |
| `arm_all_zones` | Armed away |
| `exit_delay` | Exit delay running; `delay` sets the countdown |
| `entry_delay` | Entry delay running; `delay` sets the countdown |
| `not_ready` | Not ready to arm |
| `in_alarm` | Alarm is going off |
| `arming_stay` | Arming home |
| `arming_night` | Arming night |
| `arming_away` | Arming away |

Optional fields: `delay` (0 to 255 seconds, only for `exit_delay` / `entry_delay`) and `audiblenotif`
(the Develco converter defaults it to 1, which lets the keypad beep).

Zigbee2MQTT stores the last status in memory to answer the keypad's polls. After a Zigbee2MQTT restart that memory is
empty, so send the current status again when `zigbee2mqtt/bridge/state` becomes `online`.

## Typical exchange (arm away with a 30 s exit delay)

```text
keypad -> zigbee2mqtt/Hall keypad      {"action":"arm_all_zones","action_code":"1234","action_zone":23,"action_transaction":99}
server -> zigbee2mqtt/Hall keypad/set  {"arm_mode":{"transaction":99,"mode":"arm_all_zones"}}
server -> zigbee2mqtt/Hall keypad/set  {"arm_mode":{"mode":"exit_delay","delay":30}}
         ... 30 seconds ...
server -> zigbee2mqtt/Hall keypad/set  {"arm_mode":{"mode":"arm_all_zones"}}
```

Wrong code:

```text
keypad -> {"action":"disarm","action_code":"0000","action_zone":23,"action_transaction":100}
server -> {"arm_mode":{"transaction":100,"mode":"invalid_code"}}
```

## Other topics worth knowing

| Topic | Use |
|---|---|
| `zigbee2mqtt/FRIENDLY_NAME/availability` | `{"state":"online"}` / `offline`, if availability is enabled in Zigbee2MQTT |
| `zigbee2mqtt/bridge/devices` | Retained device list; the keypad has `model_id` `KEYZB-110` and `definition.model` `KEYZB-110` |
| `zigbee2mqtt/bridge/state` | `online` / `offline` for Zigbee2MQTT itself |

## ZHA instead of Zigbee2MQTT

ZHA supports IAS ACE keypads natively: it creates an alarm control panel for the keypad, configured under the ZHA
integration's alarm settings (master code, failed tries, arm requires code). None of the MQTT payloads above apply
there, and this integration is for Zigbee2MQTT only.
