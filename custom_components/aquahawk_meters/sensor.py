"""Account-compatible and automatically discovered meter sensors."""

import json
from collections import Counter

from homeassistant.components.sensor import (
    SensorDeviceClass,
    SensorEntity,
    SensorEntityDescription,
    SensorStateClass,
)
from homeassistant.const import UnitOfTime, UnitOfVolume
from homeassistant.helpers.device_registry import DeviceInfo
from homeassistant.helpers.entity import EntityCategory
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, Period

DESCRIPTIONS = (
    SensorEntityDescription(
        key="reading",
        translation_key="reading",
        native_unit_of_measurement=UnitOfVolume.GALLONS,
        suggested_unit_of_measurement=UnitOfVolume.GALLONS,
        device_class=SensorDeviceClass.WATER,
        state_class=SensorStateClass.TOTAL_INCREASING,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="daily",
        translation_key="daily",
        native_unit_of_measurement=UnitOfVolume.GALLONS,
        suggested_unit_of_measurement=UnitOfVolume.GALLONS,
        device_class=SensorDeviceClass.WATER,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="last_24_hours",
        translation_key="last_24_hours",
        native_unit_of_measurement=UnitOfVolume.GALLONS,
        suggested_unit_of_measurement=UnitOfVolume.GALLONS,
        device_class=SensorDeviceClass.WATER,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="monthly",
        translation_key="monthly",
        native_unit_of_measurement=UnitOfVolume.GALLONS,
        suggested_unit_of_measurement=UnitOfVolume.GALLONS,
        device_class=SensorDeviceClass.WATER,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="yearly",
        translation_key="yearly",
        native_unit_of_measurement=UnitOfVolume.GALLONS,
        suggested_unit_of_measurement=UnitOfVolume.GALLONS,
        device_class=SensorDeviceClass.WATER,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="last_365_days",
        translation_key="last_365_days",
        native_unit_of_measurement=UnitOfVolume.GALLONS,
        suggested_unit_of_measurement=UnitOfVolume.GALLONS,
        device_class=SensorDeviceClass.WATER,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="billing_period",
        translation_key="billing_period",
        native_unit_of_measurement=UnitOfVolume.GALLONS,
        suggested_unit_of_measurement=UnitOfVolume.GALLONS,
        device_class=SensorDeviceClass.WATER,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="reading_age_hours",
        translation_key="reading_age_hours",
        native_unit_of_measurement=UnitOfTime.HOURS,
        device_class=SensorDeviceClass.DURATION,
        entity_category=EntityCategory.DIAGNOSTIC,
        suggested_display_precision=1,
    ),
    SensorEntityDescription(
        key="reading_status",
        translation_key="reading_status",
        device_class=SensorDeviceClass.ENUM,
        entity_category=EntityCategory.DIAGNOSTIC,
        options=["fresh", "stale", "no_reading"],
    ),
    SensorEntityDescription(
        key="reading_time",
        translation_key="reading_time",
        device_class=SensorDeviceClass.TIMESTAMP,
    ),
)


async def async_setup_entry(hass, config_entry, async_add_entities):
    coordinator = hass.data[DOMAIN][config_entry.entry_id]
    async_add_entities(
        [
            AquaHawkSensor(coordinator, period)
            for period in (Period.PERIOD_TODAY, Period.PERIOD_THIS_YEAR)
        ]
    )
    async_add_entities([AquaHawkQuerySensor(coordinator, config_entry)])
    known = set()

    def discover():
        counts = Counter(
            meter.designation for meter in coordinator.data.meters.values()
        )
        entities = []
        for number, meter in coordinator.data.meters.items():
            if number in known:
                continue
            known.add(number)
            name = meter.designation or "Meter"
            if counts[meter.designation] > 1:
                name += f" {number}"
            entities.extend(
                AquaHawkMeterSensor(coordinator, meter, name, description)
                for description in DESCRIPTIONS
            )
        async_add_entities(entities)

    discover()
    config_entry.async_on_unload(coordinator.async_add_listener(discover))


class AquaHawkSensor(CoordinatorEntity, SensorEntity):
    """Expose account sensors with the legacy latest-bucket semantics."""

    _attr_icon = "mdi:water"
    _attr_native_unit_of_measurement = UnitOfVolume.GALLONS
    _attr_suggested_unit_of_measurement = UnitOfVolume.GALLONS
    _attr_state_class = SensorStateClass.TOTAL_INCREASING
    _attr_device_class = SensorDeviceClass.WATER
    _attr_suggested_display_precision = 1

    def __init__(self, coordinator, period):
        super().__init__(coordinator)
        self.period = period
        account = coordinator.client.account_number
        self._attr_unique_id = f"{DOMAIN}-{account}-{period}"
        label = "Yearly" if period == Period.PERIOD_THIS_YEAR else "Today"
        self._attr_name = f"AquaHawk Meters {label} (account: {account})"

    @property
    def native_value(self):
        return self.coordinator.data.account.get(self.period)

    @property
    def available(self):
        return super().available and self.native_value is not None


class AquaHawkMeterSensor(CoordinatorEntity, SensorEntity):
    _attr_has_entity_name = True

    def __init__(self, coordinator, meter, name, description):
        super().__init__(coordinator)
        self.entity_description = description
        self.meter_number = meter.meter_number
        client = coordinator.client
        identity = (
            client.hostname.lower(),
            str(client.account_number),
            self.meter_number,
        )
        # JSON encoding avoids collisions between identifiers containing separators.
        stable_id = json.dumps(identity, separators=(",", ":"))
        self._attr_unique_id = f"{DOMAIN}-{stable_id}-{description.key}"
        self._attr_device_info = DeviceInfo(
            identifiers={(DOMAIN, stable_id)}, name=f"AquaHawk Meters {name}"
        )

    @property
    def native_value(self):
        return self.coordinator.data.values.get(self.meter_number, {}).get(
            self.entity_description.key
        )

    @property
    def extra_state_attributes(self):
        if self.entity_description.key not in {
            "daily",
            "last_24_hours",
            "monthly",
            "yearly",
            "billing_period",
            "last_365_days",
        }:
            return None
        values = self.coordinator.data.values.get(self.meter_number, {})
        as_of = values.get("usage_as_of")
        end = values.get("usage_end")
        if as_of is None or end is None:
            return None
        attributes = {"as_of": as_of.isoformat(), "data_through": end.isoformat()}
        if self.entity_description.key == "billing_period":
            start = values.get("billing_period_start")
            if start is not None:
                attributes["period_start"] = start.isoformat()
        return attributes

    @property
    def available(self):
        return (
            super().available
            and self.meter_number in self.coordinator.data.meters
            and self.native_value is not None
        )


class AquaHawkQuerySensor(CoordinatorEntity, SensorEntity):
    """Report account API activity independently of the meter observation time."""

    _attr_device_class = SensorDeviceClass.TIMESTAMP
    _attr_entity_category = EntityCategory.DIAGNOSTIC
    _attr_name = "AquaHawk Meters Last successful API query"

    def __init__(self, coordinator, entry):
        super().__init__(coordinator)
        self._attr_unique_id = f"{DOMAIN}-{entry.entry_id}-last_successful_query"

    @property
    def native_value(self):
        return self.coordinator.last_successful_query

    @property
    def available(self):
        # A later failed refresh must not hide the last successful query time.
        return self.native_value is not None

    @property
    def extra_state_attributes(self):
        return {"response_file": str(self.coordinator.response_path)}
