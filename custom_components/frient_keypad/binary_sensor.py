"""Tamper and battery low binary sensors.

On / off sensors read straight from the keypad's Zigbee2MQTT messages. They
are skipped when Zigbee2MQTT's own Home Assistant discovery already made the
same sensor, so you don't get two of each.
"""

from __future__ import annotations

from homeassistant.components.binary_sensor import (
    BinarySensorDeviceClass,
    BinarySensorEntity,
    BinarySensorEntityDescription,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import EntityCategory
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import FrientKeypadEntity
from .keypad import FrientKeypad, provided_by_zigbee2mqtt

BINARY_SENSORS = (
    BinarySensorEntityDescription(
        key="tamper",
        device_class=BinarySensorDeviceClass.TAMPER,
    ),
    BinarySensorEntityDescription(
        key="battery_low",
        device_class=BinarySensorDeviceClass.BATTERY,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up binary sensors."""
    keypad: FrientKeypad = entry.runtime_data
    # Skip values Zigbee2MQTT's own Home Assistant discovery already shows.
    async_add_entities(
        FrientKeypadBinarySensor(keypad, d)
        for d in BINARY_SENSORS
        if not provided_by_zigbee2mqtt(hass, keypad, d.key)
    )


class FrientKeypadBinarySensor(FrientKeypadEntity, BinarySensorEntity):
    """A boolean from the Zigbee2MQTT payload."""

    def __init__(
        self, keypad: FrientKeypad, description: BinarySensorEntityDescription
    ) -> None:
        """Initialise."""
        super().__init__(keypad, description.key)
        self.entity_description = description

    @property
    def is_on(self) -> bool | None:
        """Return the value."""
        value = self.keypad.state.get(self._key)
        return None if value is None else bool(value)
