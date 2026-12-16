<img src="custom_components/frient_keypad/brand/icon.png" alt="" width="96" align="right">

# Frient Intelligent Keypad for Home Assistant (via Zigbee2MQTT)

[![Validate](https://github.com/Robinson-Wu/HA-Frient-Intelligent-Keypad/actions/workflows/validate.yml/badge.svg)](https://github.com/Robinson-Wu/HA-Frient-Intelligent-Keypad/actions/workflows/validate.yml)
[![Release](https://img.shields.io/github/v/release/Robinson-Wu/HA-Frient-Intelligent-Keypad)](https://github.com/Robinson-Wu/HA-Frient-Intelligent-Keypad/releases)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

A custom integration for the **Frient Intelligent Keypad (KEPZB-110 / Develco KEYZB-110)** paired in
**Zigbee2MQTT**. It turns everything the keypad can do into things you can use in automations, and it answers the
keypad so its lights, beeps and exit-delay countdown work.

See [PAYLOADS.md](PAYLOADS.md) for the full Zigbee2MQTT payload reference.

## What the keypad can do (and what you get)

The keypad does not send single digits. You type a PIN (or hold an RFID tag) and then press a mode button; the keypad
sends the mode and the code together. So "all possible key presses" are:

| On the keypad | Event / device trigger `type` |
|---|---|
| PIN or tag + Arm away | `arm_away` |
| PIN or tag + Arm home | `arm_home` |
| PIN or tag + Arm night | `arm_night` |
| PIN or tag + Disarm | `disarm` |
| Emergency button | `emergency` |
| Wrong PIN or tag | `invalid_code` (fired in addition to the button's own event) |
| Tamper switch (removed from mount) | `tamper`, `tamper_cleared` |
| Battery low / recovered | `battery_low`, `battery_ok` |

Entities created on the keypad device:

* **Alarm** `alarm_control_panel` (built-in panel mode only)
* **Keypad** `event` entity: every item in the table above, with attributes `user`, `code_valid`, `zone`
* **Tamper** and **Battery low** binary sensors, and **Battery**, **Voltage**, **Link quality** sensors, unless
  Zigbee2MQTT discovery already provides them

Tip: Zigbee2MQTT's own `sensor.<keypad>_action_code` entity records every PIN typed into the keypad in Home
Assistant's history. Consider disabling it.

## Three modes

Pick one when you add the keypad; change it later under **Configure**.

1. **Built-in alarm panel** (default). The integration checks codes, answers the keypad, runs the exit delay,
   entry delay and siren time, and keeps the keypad display in sync. You get an `alarm_control_panel` entity to
   use with your sirens and sensors (call `alarm_control_panel.alarm_trigger` from a door sensor automation to start
   the entry delay).
2. **Control an existing alarm panel**, for example Alarmo, the `manual` platform, or any other alarm system that
   gives you an `alarm_control_panel` entity. Keypad requests are forwarded to
   that entity (with the code) and the keypad mirrors its state. If you leave the code list empty, the target panel
   checks the code; a refused service call is shown as "wrong code" on the keypad.
3. **Events only.** Nothing is answered automatically. Automations get the code and transaction and answer with
   `frient_keypad.respond` and `frient_keypad.set_panel_status`.

Codes and RFID tags are entered one per line, optionally with a name: `1234:Alice`. The name comes back as `user`
on every event, and as `changed_by` on the alarm panel, so you can tell who disarmed.

The PIN is only put on the event bus in events-only mode (or when no code list is set), because automations need it
there. It is never stored in entity attributes.

## Install

Requires Home Assistant 2025.1 or newer, the MQTT integration, and Zigbee2MQTT with the keypad paired. The repository
keeps a `hacs.json` because the Marketplace still uses it to install and update custom repositories.

**Home Assistant Marketplace (2026.11 and newer, formerly HACS):**

1. Go to **Settings > Marketplace** (admins only).
2. Select **Add from link**, enter `Robinson-Wu/HA-Frient-Intelligent-Keypad` and select **Add**. If you are asked
   for a type, choose **Integration**.
3. Open the repository's page, select **Install** and confirm the version.
4. Restart Home Assistant if a repair asks you to.

**HACS (Home Assistant before 2026.11):** HACS > ⋮ > Custom repositories > add
`https://github.com/Robinson-Wu/HA-Frient-Intelligent-Keypad` as type *Integration*, then install
**Frient Intelligent Keypad** and restart.

**Manual:** copy `custom_components/frient_keypad` into your Home Assistant `config/custom_components/` folder
(so you have `config/custom_components/frient_keypad/manifest.json`) and restart Home Assistant.

Then go to **Settings > Devices & services > Add integration > Frient Intelligent Keypad**. It reads the Zigbee2MQTT
device list and offers the keypads it finds; if none are found you can type the Zigbee2MQTT friendly name.

The integration creates its own "Frient Intelligent Keypad" device, which holds the device triggers and the event
entity. If Zigbee2MQTT's Home Assistant discovery is on, the battery, voltage and tamper entities Zigbee2MQTT already
provides are reused instead of duplicated. (On Home Assistant 2026.11 and newer a device belongs to a single
integration, so you will see two devices for the keypad: the Zigbee2MQTT one and this one.)

## Automation examples

Turn on the hall light when Alice disarms with a valid code (device trigger):

```yaml
triggers:
  - trigger: device
    domain: frient_keypad
    device_id: YOUR_KEYPAD_DEVICE_ID
    type: disarm
    valid_code_only: true
    user: Alice
actions:
  - action: light.turn_on
    target: { entity_id: light.hall }
```

Panic button sends a notification (event trigger, works in every mode):

```yaml
triggers:
  - trigger: event
    event_type: frient_keypad_event
    event_data: { type: emergency }
actions:
  - action: notify.mobile_app_phone
    data: { message: "Keypad emergency button pressed!" }
```

Wrong code entered, using the event entity:

```yaml
triggers:
  - trigger: state
    entity_id: event.hall_keypad_last_action
    attribute: event_type
    to: invalid_code
```

Events-only mode: validate the PIN yourself and answer the keypad:

```yaml
triggers:
  - trigger: event
    event_type: frient_keypad_event
    event_data: { type: arm_away }
actions:
  - if: "{{ trigger.event.data.code == '1234' }}"
    then:
      - action: frient_keypad.respond
        data:
          device_id: "{{ trigger.event.data.device_id }}"
          transaction: "{{ trigger.event.data.transaction }}"
          mode: arm_all_zones
      - action: frient_keypad.set_panel_status
        data:
          device_id: "{{ trigger.event.data.device_id }}"
          mode: exit_delay
          delay: 30
    else:
      - action: frient_keypad.respond
        data:
          device_id: "{{ trigger.event.data.device_id }}"
          transaction: "{{ trigger.event.data.transaction }}"
          mode: invalid_code
```

### Event data (`frient_keypad_event`)

| Key | Example | Notes |
|---|---|---|
| `type` | `arm_away` | See the table at the top |
| `action` | `arm_all_zones` | Raw Zigbee2MQTT action |
| `device_id` | `a1b2...` | Home Assistant device id |
| `name` | `Hall keypad` | Zigbee2MQTT friendly name |
| `code_valid` | `true` / `false` / `null` | `null` when no code list is configured |
| `user` | `Alice` | Name from the code list |
| `code` | `1234` | Events-only mode, or no code list set |
| `transaction` | `99` | Needed for `frient_keypad.respond` |
| `zone` | `23` | |
| `requested` | `disarm` | On `invalid_code`: what was attempted |

## ZHA

This integration is for Zigbee2MQTT. ZHA already supports this keypad natively as an alarm control panel (set the
code under the ZHA integration's alarm options), so no custom integration is needed there.

## Using it with an alarm system

The integration does not depend on any alarm system, and no alarm system needs to know about it. Use
**Control an existing alarm panel** mode and point it at your alarm's `alarm_control_panel` entity. Leave the
code list empty so your alarm checks the codes (and its own user names, guest codes and so on apply). Your alarm
can also use the `frient_keypad_event` event and the `frient_keypad.set_panel_status` action, for example to beep
the entry delay countdown or to log which keypad was used. To find every keypad, use the template
`integration_entities('frient_keypad')`.

## Development

```bash
pip install pytest-homeassistant-custom-component
pytest
```

Every push runs [hassfest](https://developers.home-assistant.io/docs/creating_integration_manifest/), the
Marketplace (HACS) repository check and the tests (`.github/workflows/validate.yml`).

### Releasing

1. Update `version` in `custom_components/frient_keypad/manifest.json` and add a section to
   [CHANGELOG.md](CHANGELOG.md).
2. Publish a GitHub release whose tag is that version (`v1.2.3` or `1.2.3`).
3. The release workflow checks the tag matches the manifest and attaches `frient_keypad.zip`. The Marketplace
   offers the new version to everyone who installed it.

## Licence and trademarks

The code is released under the [MIT licence](LICENSE).

This is an independent community project. It is not made, endorsed or supported by Frient or Develco.
"Frient" and "Develco" are trademarks of their owners and are used here only to say which device this works with.
The integration's icon is a generic keypad drawing, not a Frient logo.
