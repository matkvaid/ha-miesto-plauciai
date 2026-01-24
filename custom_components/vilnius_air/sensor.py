"""Vilnius Air Quality sensors."""
from homeassistant.components.sensor import SensorEntity, SensorStateClass
from homeassistant.helpers.update_coordinator import CoordinatorEntity

from .const import DOMAIN, CONF_SENSOR_INDEX

# All possible sensors with their display names and units
ALL_SENSORS = {
    "pm1": ("PM1", "µg/m³", "mdi:blur"),
    "pm2_5": ("PM2.5", "µg/m³", "mdi:blur"),
    "pm10": ("PM10", "µg/m³", "mdi:blur"),
    "so2_ug_m3": ("SO2", "µg/m³", "mdi:molecule"),
    "co_mg_m3": ("CO", "mg/m³", "mdi:molecule-co"),
    "voc": ("VOC", "ppb", "mdi:air-filter"),
    "nh3_ug_m3": ("NH3", "µg/m³", "mdi:molecule"),
    "no2_ug_m3": ("NO2", "µg/m³", "mdi:molecule"),
    "no_ug_m3": ("NO", "µg/m³", "mdi:molecule"),
    "o3_ug_m3": ("O3", "µg/m³", "mdi:molecule"),
}

# ----------------------------
# AQI / OUI configuration (EU / LT aligned)
# ----------------------------

AQI_LIMITS = {
    "pm2_5": [(0, 10), (10, 20), (20, 25), (25, 50), (50, float("inf"))],
    "pm10": [(0, 20), (20, 40), (40, 50), (50, 100), (100, float("inf"))],
    "no2_ug_m3": [(0, 40), (40, 90), (90, 120), (120, 230), (230, float("inf"))],
    "o3_ug_m3": [(0, 50), (50, 100), (100, 130), (130, 240), (240, float("inf"))],
    "so2_ug_m3": [(0, 100), (100, 200), (200, 350), (350, 500), (500, float("inf"))],
    "co_mg_m3": [(0, 5), (5, 7), (7, 10), (10, 20), (20, float("inf"))],
    "nh3_ug_m3": [(0, 200), (200, 400), (400, 800), (800, 1200), (1200, float("inf"))],
}

AQI_LT_LABELS = {
    1: "Labai gera",
    2: "Gera",
    3: "Vidutinė",
    4: "Prasta",
    5: "Labai prasta",
}

AQI_NUMERIC_BANDS = {
    1: (0, 25),
    2: (26, 50),
    3: (51, 100),
    4: (101, 150),
    5: (151, 500),
}


def _pollutant_sub_index(pollutant, value):
    if value is None or pollutant not in AQI_LIMITS:
        return None
    for idx, (low, high) in enumerate(AQI_LIMITS[pollutant], start=1):
        if low <= value < high:
            return idx, low, high
    return None


def _gradual_aqi(pollutant, value):
    res = _pollutant_sub_index(pollutant, value)
    if not res:
        return None
    idx, c_low, c_high = res
    aqi_low, aqi_high = AQI_NUMERIC_BANDS[idx]
    return round(
        aqi_low + (value - c_low) * (aqi_high - aqi_low) / (c_high - c_low),
        1,
    )


async def async_setup_entry(hass, entry, async_add_entities):
    """Set up Vilnius Air Quality sensors."""
    from .coordinator import VilniusAirCoordinator

    sensor_index = entry.data[CONF_SENSOR_INDEX]
    coordinator = VilniusAirCoordinator(hass, sensor_index)

    await coordinator.async_config_entry_first_refresh()

    entities = []
    if coordinator.data:
        for key, (name, unit, icon) in ALL_SENSORS.items():
            if key in coordinator.data:
                entities.append(
                    VilniusAirSensor(coordinator, entry.entry_id, sensor_index, key, name, unit, icon)
                )

    # Add AQI sensors (do not remove existing ones)
    entities.append(VilniusAirQualityTextSensor(coordinator, entry.entry_id, sensor_index))
    entities.append(VilniusAirAQINumericSensor(coordinator, entry.entry_id, sensor_index))

    async_add_entities(entities)


class VilniusAirSensor(CoordinatorEntity, SensorEntity):
    """Vilnius Air Quality sensor."""

    def __init__(self, coordinator, entry_id, sensor_index, key, name, unit, icon):
        super().__init__(coordinator)
        self._key = key
        self._sensor_index = sensor_index
        self._attr_name = f"Vilnius Air {sensor_index} {name}"
        self._attr_native_unit_of_measurement = unit
        self._attr_unique_id = f"{entry_id}_{key}"
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_icon = icon
        self.entity_id = f"sensor.vilnius_air_{sensor_index}_{key}"
        self._attr_device_info = {
            "identifiers": {(DOMAIN, entry_id)},
            "name": f"Vilnius Air Sensor {sensor_index}",
            "manufacturer": "Vilnius City",
            "model": "Air Quality Monitor",
        }

    @property
    def native_value(self):
        if self.coordinator.data:
            return self.coordinator.data.get(self._key)
        return None

    @property
    def available(self):
        return self.coordinator.last_update_success and self.coordinator.data is not None


class VilniusAirQualityTextSensor(CoordinatorEntity, SensorEntity):
    """Textual LT air quality (OUI)."""

    def __init__(self, coordinator, entry_id, sensor_index):
        super().__init__(coordinator)
        self._attr_name = f"Vilnius Air {sensor_index} Oro kokybė"
        self._attr_unique_id = f"{entry_id}_aqi_text"
        self.entity_id = f"sensor.vilnius_air_{sensor_index}_air_quality"
        self._attr_icon = "mdi:leaf"

    @property
    def native_value(self):
        worst = 0
        data = self.coordinator.data or {}
        for p in AQI_LIMITS:
            res = _pollutant_sub_index(p, data.get(p))
            if res:
                worst = max(worst, res[0])
        return AQI_LT_LABELS.get(worst) if worst else None


class VilniusAirAQINumericSensor(CoordinatorEntity, SensorEntity):
    """Gradual numeric AQI (0–500) for weather cards."""

    def __init__(self, coordinator, entry_id, sensor_index):
        super().__init__(coordinator)
        self._attr_name = f"Vilnius Air {sensor_index} AQI"
        self._attr_unique_id = f"{entry_id}_aqi_numeric"
        self.entity_id = f"sensor.vilnius_air_{sensor_index}_aqi"
        self._attr_unit_of_measurement = "AQI"
        self._attr_state_class = SensorStateClass.MEASUREMENT
        self._attr_icon = "mdi:weather-hazy"

    @property
    def native_value(self):
        data = self.coordinator.data or {}
        values = []
        for p in AQI_LIMITS:
            aqi = _gradual_aqi(p, data.get(p))
            if aqi is not None:
                values.append(aqi)
        return max(values) if values else None

    @property
    def extra_state_attributes(self):
        data = self.coordinator.data or {}
        worst_pollutant = None
        worst_value = -1
        for p in AQI_LIMITS:
            aqi = _gradual_aqi(p, data.get(p))
            if aqi is not None and aqi > worst_value:
                worst_value = aqi
                worst_pollutant = p
        return {
            "dominant_pollutant": worst_pollutant,
            "scale": "EU / LT AQI (gradual)",
        }
