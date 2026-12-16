"""Battery, voltage and link quality sensors.

Number sensors read from the keypad's Zigbee2MQTT messages. Like the binary
sensors, they are skipped when Zigbee2MQTT discovery already provides them.
"""

from __future__ import annotations

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.config_entries import ConfigEntry
from homeassistant.const import (
    PERCENTAGE,
    EntityCategory,
    UnitOfElectricPotential,
)
from homeassistant.core import HomeAssistant
from homeassistant.helpers.entity_platform import AddEntitiesCallback

from .entity import FrientKeypadEntity
from .keypad import FrientKeypad, provided_by_zigbee2mqtt

SENSORS = (
    SensorEntityDescription(
        key="battery",
        device_class=SensorDeviceClass.BATTERY,
        native_unit_of_measurement=PERCENTAGE,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="voltage",
        device_class=SensorDeviceClass.VOLTAGE,
        native_unit_of_measurement=UnitOfElectricPotential.MILLIVOLT,
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
    ),
    SensorEntityDescription(
        key="linkquality",
        translation_key="linkquality",
        state_class=SensorStateClass.MEASUREMENT,
        entity_category=EntityCategory.DIAGNOSTIC,
        entity_registry_enabled_default=False,
    ),
)


async def async_setup_entry(
    hass: HomeAssistant, entry: ConfigEntry, async_add_entities: AddEntitiesCallback
) -> None:
    """Set up sensors."""
    keypad: FrientKeypad = entry.runtime_data
    # Skip values Zigbee2MQTT's own Home Assistant discovery already shows.
    async_add_entities(
        FrientKeypadSensor(keypad, d)
        for d in SENSORS
        if not provided_by_zigbee2mqtt(hass, keypad, d.key)
    )


class FrientKeypadSensor(FrientKeypadEntity, SensorEntity):
    """A numeric value from the Zigbee2MQTT payload."""

    def __init__(self, keypad: FrientKeypad, description: SensorEntityDescription) -> None:
        """Initialise."""
        super().__init__(keypad, description.key)
        self.entity_description = description

    @property
    def native_value(self):
        """Return the value."""
        return self.keypad.state.get(self._key)
