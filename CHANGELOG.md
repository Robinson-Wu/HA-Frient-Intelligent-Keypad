# Changelog

All notable changes to the Frient Intelligent Keypad integration.
Versions follow [semantic versioning](https://semver.org/).

## 1.0.1 (2026-12-16)

First public release. No change in behaviour from 1.0.0.

- Licence (MIT), changelog and bug report form.
- Its own brand icon (Home Assistant 2026.3 and newer show it from the
  integration folder).
- Manifest category: Security & safety > Alarm systems.
- Validation (hassfest, Marketplace check, tests) and release workflows.
- README additions and plain-English code comments.

## 1.0.0 (2026-11-27)

First version (private).

- Frient Intelligent Keypad (KEPZB-110 / Develco KEYZB-110) on Zigbee2MQTT.
- Three modes: built-in alarm panel, control an existing alarm panel (for
  example Alarmo, the manual panel, or any other alarm system that has an
  `alarm_control_panel` entity), and events only.
- `frient_keypad_event` bus event, an event entity, device triggers, tamper,
  battery, voltage and link quality entities.
- `frient_keypad.respond` and `frient_keypad.set_panel_status` actions.
