# Changelog

All notable changes to the Frient Intelligent Keypad integration.
Versions follow [semantic versioning](https://semver.org/).

## 1.0.0 (2026-12-16)

First public release.

- Frient Intelligent Keypad (KEPZB-110 / Develco KEYZB-110) on Zigbee2MQTT.
- Three modes: built-in alarm panel, control an existing alarm panel (for
  example Alarmo, the manual panel, or any other alarm system that has an
  `alarm_control_panel` entity), and events only.
- `frient_keypad_event` bus event, an event entity, device triggers, tamper,
  battery, voltage and link quality entities.
- `frient_keypad.respond` and `frient_keypad.set_panel_status` actions.
- Its own brand icon (Home Assistant 2026.3 and newer show it from the
  integration folder).
- Ready for the Home Assistant Marketplace: licence (MIT), category, and
  validation and release workflows.
