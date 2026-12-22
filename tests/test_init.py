"""Entity, logic and persistence tests."""

from datetime import time, timedelta

from homeassistant.components.climate import (
    ATTR_HVAC_MODE,
    ATTR_PRESET_MODE,
    ATTR_TARGET_TEMP_HIGH,
    ATTR_TARGET_TEMP_LOW,
    DOMAIN as CLIMATE_DOMAIN,
    SERVICE_SET_HVAC_MODE,
    SERVICE_SET_PRESET_MODE,
    SERVICE_SET_TEMPERATURE,
    SERVICE_TURN_OFF,
    SERVICE_TURN_ON,
    ClimateEntityFeature,
    HVACMode,
)
from homeassistant.components.number import (
    ATTR_VALUE as NUMBER_ATTR_VALUE,
    DOMAIN as NUMBER_DOMAIN,
    SERVICE_SET_VALUE as NUMBER_SET_VALUE,
)
from homeassistant.components.time import (
    ATTR_TIME,
    DOMAIN as TIME_DOMAIN,
    SERVICE_SET_VALUE as TIME_SET_VALUE,
)
from homeassistant.config_entries import ConfigEntryState
from homeassistant.const import (
    ATTR_ENTITY_ID,
    ATTR_SUPPORTED_FEATURES,
    ATTR_TEMPERATURE,
    ATTR_UNIT_OF_MEASUREMENT,
    EntityCategory,
)
from homeassistant.core import HomeAssistant
from homeassistant.exceptions import ServiceValidationError
from homeassistant.helpers import device_registry as dr, entity_registry as er
from homeassistant.helpers.entity_component import async_update_entity
from homeassistant.util import dt as dt_util
import pytest
from pytest_homeassistant_custom_component.common import (
    MockConfigEntry,
    async_fire_time_changed,
)

from custom_components.heating_profile.const import DOMAIN, SERVICE_SET_PROFILE
from custom_components.heating_profile.profile import is_day

CLIMATE = "climate.living_room"
DAY_TEMP = "number.living_room_day_minimum"
DAY_MAX = "number.living_room_day_maximum"
NIGHT_TEMP = "number.living_room_night_minimum"
NIGHT_MAX = "number.living_room_night_maximum"
MORNING_TEMP = "number.living_room_morning_minimum"
MORNING_MAX = "number.living_room_morning_maximum"
MORNING_DURATION = "number.living_room_morning_duration"
DAY_START = "time.living_room_day_starts"
NIGHT_START = "time.living_room_night_starts"
HOLIDAY = "switch.living_room_holiday_mode"
HOLIDAY_TEMP = "number.living_room_holiday_minimum"
START_DAY = "button.living_room_start_day_now"
START_NIGHT = "button.living_room_start_night_now"


async def set_number(hass: HomeAssistant, entity_id: str, value: float) -> None:
    await hass.services.async_call(
        NUMBER_DOMAIN,
        NUMBER_SET_VALUE,
        {ATTR_ENTITY_ID: entity_id, NUMBER_ATTR_VALUE: value},
        blocking=True,
    )


async def set_time(hass: HomeAssistant, entity_id: str, value: str) -> None:
    await hass.services.async_call(
        TIME_DOMAIN,
        TIME_SET_VALUE,
        {ATTR_ENTITY_ID: entity_id, ATTR_TIME: value},
        blocking=True,
    )


async def climate_call(hass: HomeAssistant, service: str, **data) -> None:
    await hass.services.async_call(
        CLIMATE_DOMAIN, service, {ATTR_ENTITY_ID: CLIMATE, **data}, blocking=True
    )


async def tick(hass: HomeAssistant, local_time, hour: int, minute: int = 0) -> None:
    """Move the clock forward to a local time and fire due timers."""
    local_time(hour, minute)
    async_fire_time_changed(hass)
    await hass.async_block_till_done()


async def test_device_and_entities(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """One device: climate, holiday mode, buttons and configuration entities."""
    device_reg = dr.async_get(hass)
    devices = dr.async_entries_for_config_entry(device_reg, entry.entry_id)
    assert len(devices) == 1
    device = devices[0]
    assert device.identifiers == {(DOMAIN, entry.entry_id)}
    assert device.name == "Living room"
    assert device.manufacturer == "Custom"
    assert device.model == "Heating profile"

    entity_reg = er.async_get(hass)
    entities = {
        e.entity_id: e
        for e in er.async_entries_for_config_entry(entity_reg, entry.entry_id)
    }
    assert set(entities) == {
        CLIMATE,
        DAY_TEMP,
        DAY_MAX,
        NIGHT_TEMP,
        NIGHT_MAX,
        MORNING_TEMP,
        MORNING_MAX,
        MORNING_DURATION,
        HOLIDAY,
        HOLIDAY_TEMP,
        DAY_START,
        NIGHT_START,
        START_DAY,
        START_NIGHT,
    }
    assert all(e.device_id == device.id for e in entities.values())
    assert entities[START_DAY].unique_id == f"{entry.entry_id}_start_day"
    assert entities[START_NIGHT].unique_id == f"{entry.entry_id}_start_night"
    assert entities[CLIMATE].unique_id == f"{entry.entry_id}_climate"
    assert entities[CLIMATE].entity_category is None
    for entity_id in (
        DAY_TEMP,
        DAY_MAX,
        NIGHT_TEMP,
        NIGHT_MAX,
        MORNING_TEMP,
        MORNING_MAX,
        MORNING_DURATION,
        DAY_START,
        NIGHT_START,
    ):
        assert entities[entity_id].entity_category is EntityCategory.CONFIG
    # The minimum keeps the unique ID it had before ranges existed.
    assert entities[DAY_TEMP].unique_id == f"{entry.entry_id}_day_temp"
    assert entities[DAY_MAX].unique_id == f"{entry.entry_id}_day_temp_high"

    assert hass.states.get(DAY_TEMP).state == "21.0"
    assert hass.states.get(NIGHT_TEMP).state == "17.0"
    assert hass.states.get(DAY_MAX).state == "25.0"
    assert hass.states.get(NIGHT_MAX).state == "24.0"
    assert hass.states.get(DAY_START).state == "06:00:00"
    assert hass.states.get(NIGHT_START).state == "22:00:00"

    day = hass.states.get(DAY_TEMP)
    assert day.attributes["min"] == 5
    assert day.attributes["max"] == 30
    assert day.attributes["step"] == 0.5
    assert day.attributes[ATTR_UNIT_OF_MEASUREMENT] == "°C"
    assert day.attributes["device_class"] == "temperature"

    # The morning is off and starts as a copy of the day range.
    assert hass.states.get(MORNING_TEMP).state == "21.0"
    assert hass.states.get(MORNING_MAX).state == "25.0"
    duration = hass.states.get(MORNING_DURATION)
    assert duration.state == "0"
    assert duration.attributes["min"] == 0
    assert duration.attributes["max"] == 240
    assert duration.attributes["step"] == 5
    assert duration.attributes[ATTR_UNIT_OF_MEASUREMENT] == "min"


async def test_climate_defaults(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """The climate entity looks like a thermostat and exposes the profile."""
    state = hass.states.get(CLIMATE)
    assert state.state == HVACMode.HEAT
    attrs = state.attributes
    assert attrs["hvac_modes"] == [
        HVACMode.HEAT,
        HVACMode.COOL,
        HVACMode.HEAT_COOL,
        HVACMode.OFF,
    ]
    assert attrs["preset_modes"] == ["day", "night"]
    assert attrs[ATTR_PRESET_MODE] == "day"
    assert attrs[ATTR_TEMPERATURE] == 21.0
    assert attrs[ATTR_TARGET_TEMP_LOW] is None
    assert attrs[ATTR_TARGET_TEMP_HIGH] is None
    assert attrs["min_temp"] == 5
    assert attrs["max_temp"] == 30
    assert attrs["target_temp_step"] == 0.5
    assert attrs[ATTR_SUPPORTED_FEATURES] == (
        ClimateEntityFeature.TARGET_TEMPERATURE
        | ClimateEntityFeature.TARGET_TEMPERATURE_RANGE
        | ClimateEntityFeature.PRESET_MODE
        | ClimateEntityFeature.TURN_ON
        | ClimateEntityFeature.TURN_OFF
    )
    assert attrs["period"] == "day"
    assert attrs["day_temp"] == 21.0
    assert attrs["day_temp_high"] == 25.0
    assert attrs["night_temp"] == 17.0
    assert attrs["night_temp_high"] == 24.0
    assert attrs["morning_temp"] == 21.0
    assert attrs["morning_temp_high"] == 25.0
    assert attrs["morning_duration"] == 0
    assert attrs["day_start"] == "06:00:00"
    assert attrs["night_start"] == "22:00:00"
    assert attrs["override"] is False
    assert attrs["next_switch"].startswith("2026-01-15T22:00:00")


async def test_hvac_modes_and_turn_on(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Heat, cool, heat_cool and off are stored; turn_on restores the last one."""
    await climate_call(hass, SERVICE_SET_HVAC_MODE, **{ATTR_HVAC_MODE: "cool"})
    assert hass.states.get(CLIMATE).state == HVACMode.COOL

    await climate_call(hass, SERVICE_TURN_OFF)
    assert hass.states.get(CLIMATE).state == HVACMode.OFF

    await climate_call(hass, SERVICE_TURN_ON)
    assert hass.states.get(CLIMATE).state == HVACMode.COOL

    # heat_cool is restored by turn_on like heat/cool.
    await climate_call(hass, SERVICE_SET_HVAC_MODE, **{ATTR_HVAC_MODE: "heat_cool"})
    assert hass.states.get(CLIMATE).state == HVACMode.HEAT_COOL
    await climate_call(hass, SERVICE_TURN_OFF)
    await climate_call(hass, SERVICE_TURN_ON)
    assert hass.states.get(CLIMATE).state == HVACMode.HEAT_COOL


async def test_target_per_mode(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Heat shows the minimum, cool the maximum, heat_cool the range, off none."""
    expected = {
        "heat": (21.0, None, None),
        "cool": (25.0, None, None),
        "heat_cool": (None, 21.0, 25.0),
        "off": (None, None, None),
    }
    for mode, (temp, low, high) in expected.items():
        await climate_call(hass, SERVICE_SET_HVAC_MODE, **{ATTR_HVAC_MODE: mode})
        attrs = hass.states.get(CLIMATE).attributes
        assert attrs[ATTR_TEMPERATURE] == temp, mode
        assert attrs[ATTR_TARGET_TEMP_LOW] == low, mode
        assert attrs[ATTR_TARGET_TEMP_HIGH] == high, mode


async def test_set_temperature_changes_active_period(
    hass: HomeAssistant, local_time, entry: MockConfigEntry
) -> None:
    """The thermostat's target edits the temperature of the current period."""
    await climate_call(hass, SERVICE_SET_TEMPERATURE, **{ATTR_TEMPERATURE: 22.5})
    assert hass.states.get(DAY_TEMP).state == "22.5"
    assert hass.states.get(NIGHT_TEMP).state == "17.0"
    assert hass.states.get(CLIMATE).attributes[ATTR_TEMPERATURE] == 22.5

    # In cool mode the target is the maximum of the (night) period.
    await tick(hass, local_time, 23)
    await climate_call(
        hass,
        SERVICE_SET_TEMPERATURE,
        **{ATTR_TEMPERATURE: 23, ATTR_HVAC_MODE: "cool"},
    )
    assert hass.states.get(NIGHT_MAX).state == "23.0"
    assert hass.states.get(NIGHT_TEMP).state == "17.0"
    assert hass.states.get(DAY_TEMP).state == "22.5"
    state = hass.states.get(CLIMATE)
    assert state.state == HVACMode.COOL
    assert state.attributes[ATTR_TEMPERATURE] == 23


async def test_set_range(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """A low/high pair sets the active period's range in any mode."""
    await climate_call(
        hass,
        SERVICE_SET_TEMPERATURE,
        **{
            ATTR_HVAC_MODE: "heat_cool",
            ATTR_TARGET_TEMP_LOW: 20,
            ATTR_TARGET_TEMP_HIGH: 24.5,
        },
    )
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs[ATTR_TARGET_TEMP_LOW] == 20
    assert attrs[ATTR_TARGET_TEMP_HIGH] == 24.5
    assert hass.states.get(DAY_TEMP).state == "20.0"
    assert hass.states.get(DAY_MAX).state == "24.5"
    assert hass.states.get(NIGHT_TEMP).state == "17.0"

    # A single temperature in heat_cool centers the range on it.
    await climate_call(hass, SERVICE_SET_TEMPERATURE, **{ATTR_TEMPERATURE: 23})
    attrs = hass.states.get(CLIMATE).attributes
    assert (attrs[ATTR_TARGET_TEMP_LOW], attrs[ATTR_TARGET_TEMP_HIGH]) == (21.0, 25.5)

    # Near the limit the range keeps its width.
    await climate_call(hass, SERVICE_SET_TEMPERATURE, **{ATTR_TEMPERATURE: 30})
    attrs = hass.states.get(CLIMATE).attributes
    assert (attrs[ATTR_TARGET_TEMP_LOW], attrs[ATTR_TARGET_TEMP_HIGH]) == (25.5, 30.0)


async def test_min_range_is_kept(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """Minimum and maximum stay at least 1 °C apart; the edited value wins."""
    await set_number(hass, DAY_TEMP, 25)
    assert hass.states.get(DAY_TEMP).state == "25.0"
    assert hass.states.get(DAY_MAX).state == "26.0"

    await set_number(hass, DAY_MAX, 20)
    assert hass.states.get(DAY_MAX).state == "20.0"
    assert hass.states.get(DAY_TEMP).state == "19.0"

    # At the edges the pushed value is clamped and the edited one gives way.
    await set_number(hass, NIGHT_TEMP, 30)
    assert hass.states.get(NIGHT_TEMP).state == "29.0"
    assert hass.states.get(NIGHT_MAX).state == "30.0"
    await set_number(hass, NIGHT_MAX, 5)
    assert hass.states.get(NIGHT_TEMP).state == "5.0"
    assert hass.states.get(NIGHT_MAX).state == "6.0"

    # Equal low/high from the climate action is widened, too.
    await climate_call(
        hass,
        SERVICE_SET_TEMPERATURE,
        **{ATTR_TARGET_TEMP_LOW: 22, ATTR_TARGET_TEMP_HIGH: 22},
    )
    assert hass.states.get(DAY_TEMP).state == "22.0"
    assert hass.states.get(DAY_MAX).state == "23.0"


async def test_set_temperature_out_of_range(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Targets outside 5..30 are rejected."""
    with pytest.raises(ServiceValidationError):
        await climate_call(hass, SERVICE_SET_TEMPERATURE, **{ATTR_TEMPERATURE: 35})
    with pytest.raises(ServiceValidationError):
        await set_number(hass, DAY_TEMP, 31)
    assert hass.states.get(DAY_TEMP).state == "21.0"


async def test_config_entities_update_climate(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Changing a configuration entity updates the climate entity right away."""
    await set_number(hass, DAY_TEMP, 22.5)
    await set_number(hass, NIGHT_TEMP, 16)
    await set_time(hass, DAY_START, "07:30:00")
    await set_time(hass, NIGHT_START, "21:15")

    attrs = hass.states.get(CLIMATE).attributes
    assert attrs[ATTR_TEMPERATURE] == 22.5
    assert attrs["day_temp"] == 22.5
    assert attrs["night_temp"] == 16.0
    assert attrs["day_start"] == "07:30:00"
    assert attrs["night_start"] == "21:15:00"

    # Moving night start before "now" (12:00) switches to night right away.
    await set_time(hass, NIGHT_START, "11:00")
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs[ATTR_TEMPERATURE] == 16.0
    assert attrs[ATTR_PRESET_MODE] == "night"


async def test_set_profile_action(hass: HomeAssistant, entry: MockConfigEntry) -> None:
    """heating_profile.set_profile changes several settings at once."""
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_PROFILE,
        {
            ATTR_ENTITY_ID: CLIMATE,
            "day_temperature": 20.5,
            "day_temperature_high": 26,
            "night_temperature": 18,
            "night_temperature_high": 23.5,
            "morning_temperature": 23,
            "morning_temperature_high": 27,
            "morning_duration": 45,
            "day_start": "05:30",
            "night_start": "23:00:00",
        },
        blocking=True,
    )
    assert hass.states.get(MORNING_TEMP).state == "23.0"
    assert hass.states.get(MORNING_MAX).state == "27.0"
    assert hass.states.get(MORNING_DURATION).state == "45"
    assert hass.states.get(DAY_TEMP).state == "20.5"
    assert hass.states.get(DAY_MAX).state == "26.0"
    assert hass.states.get(NIGHT_TEMP).state == "18.0"
    assert hass.states.get(NIGHT_MAX).state == "23.5"
    assert hass.states.get(DAY_START).state == "05:30:00"
    assert hass.states.get(NIGHT_START).state == "23:00:00"

    # Partial update keeps the other values.
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_PROFILE,
        {ATTR_ENTITY_ID: CLIMATE, "night_temperature": 17.5},
        blocking=True,
    )
    assert hass.states.get(NIGHT_TEMP).state == "17.5"
    assert hass.states.get(DAY_TEMP).state == "20.5"

    with pytest.raises(Exception, match="value must be at most 30"):
        await hass.services.async_call(
            DOMAIN,
            SERVICE_SET_PROFILE,
            {ATTR_ENTITY_ID: CLIMATE, "day_temperature": 40},
            blocking=True,
        )


@pytest.mark.parametrize(
    ("hour", "minute", "period", "temp"),
    [
        (5, 59, "night", 17.0),
        (6, 0, "day", 21.0),
        (12, 0, "day", 21.0),
        (21, 59, "day", 21.0),
        (22, 0, "night", 17.0),
        (0, 0, "night", 17.0),
    ],
)
async def test_day_night_default_range(
    hass: HomeAssistant,
    local_time,
    entry: MockConfigEntry,
    hour: int,
    minute: int,
    period: str,
    temp: float,
) -> None:
    """Default range 06:00-22:00, boundaries included at start."""
    local_time(hour, minute)
    await async_update_entity(hass, CLIMATE)

    attrs = hass.states.get(CLIMATE).attributes
    assert attrs[ATTR_TEMPERATURE] == temp
    assert attrs["period"] == period
    assert attrs[ATTR_PRESET_MODE] == period


@pytest.mark.parametrize(
    ("hour", "minute", "period"),
    [
        (19, 59, "night"),
        (20, 0, "day"),
        (23, 59, "day"),
        (0, 0, "day"),
        (3, 59, "day"),
        (4, 0, "night"),
        (12, 0, "night"),
    ],
)
async def test_day_range_crossing_midnight(
    hass: HomeAssistant,
    local_time,
    entry: MockConfigEntry,
    hour: int,
    minute: int,
    period: str,
) -> None:
    """Day from 20:00 to 04:00 (e.g. night shift) wraps around midnight."""
    await set_time(hass, DAY_START, "20:00")
    await set_time(hass, NIGHT_START, "04:00")

    local_time(hour, minute)
    await async_update_entity(hass, CLIMATE)

    attrs = hass.states.get(CLIMATE).attributes
    assert attrs["period"] == period
    assert attrs[ATTR_TEMPERATURE] == (21.0 if period == "day" else 17.0)


def test_is_day_equal_times_is_night() -> None:
    """An empty day range means it is always night."""
    assert not is_day(time(6), time(6), time(6))
    assert not is_day(time(12), time(6), time(6))


async def test_minute_tick_switches_period(
    hass: HomeAssistant, local_time, entry: MockConfigEntry
) -> None:
    """Crossing the night start is picked up by the minute tick."""
    await tick(hass, local_time, 21, 59)
    state = hass.states.get(CLIMATE)
    assert state.attributes["period"] == "day"
    assert state.attributes["next_switch"].startswith("2026-01-15T22:00:00")

    await tick(hass, local_time, 22, 0)
    state = hass.states.get(CLIMATE)
    assert state.attributes["period"] == "night"
    assert state.attributes[ATTR_TEMPERATURE] == 17.0
    assert state.attributes["next_switch"].startswith("2026-01-16T06:00:00")


async def test_preset_overrides_until_next_switch(
    hass: HomeAssistant, local_time, entry: MockConfigEntry
) -> None:
    """Choosing the other preset forces it until the schedule switches."""
    await climate_call(hass, SERVICE_SET_PRESET_MODE, **{ATTR_PRESET_MODE: "night"})
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs[ATTR_PRESET_MODE] == "night"
    assert attrs[ATTR_TEMPERATURE] == 17.0
    assert attrs["override"] is True
    assert attrs["next_switch"].startswith("2026-01-15T22:00:00")

    # Editing the target during the override changes the night temperature.
    await climate_call(hass, SERVICE_SET_TEMPERATURE, **{ATTR_TEMPERATURE: 17.5})
    assert hass.states.get(NIGHT_TEMP).state == "17.5"

    await tick(hass, local_time, 21, 59)
    assert hass.states.get(CLIMATE).attributes["override"] is True

    # At 22:00 the schedule is night anyway; the override is gone.
    await tick(hass, local_time, 22, 0)
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs["override"] is False
    assert attrs[ATTR_PRESET_MODE] == "night"

    # Forcing day at night lasts until the next switch (06:00).
    await tick(hass, local_time, 23, 0)
    await climate_call(hass, SERVICE_SET_PRESET_MODE, **{ATTR_PRESET_MODE: "day"})
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs[ATTR_PRESET_MODE] == "day"
    assert attrs[ATTR_TEMPERATURE] == 21.0
    assert attrs["next_switch"].startswith("2026-01-16T06:00:00")

    # Selecting the scheduled period again cancels the override.
    await climate_call(hass, SERVICE_SET_PRESET_MODE, **{ATTR_PRESET_MODE: "night"})
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs["override"] is False
    assert attrs[ATTR_PRESET_MODE] == "night"


async def test_changing_schedule_clears_override(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """An override belongs to the old schedule and is dropped on changes."""
    await climate_call(hass, SERVICE_SET_PRESET_MODE, **{ATTR_PRESET_MODE: "night"})
    await set_time(hass, NIGHT_START, "23:00")
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs["override"] is False
    assert attrs[ATTR_PRESET_MODE] == "day"


async def test_persistence_after_reload(
    hass: HomeAssistant, local_time, entry: MockConfigEntry, hass_storage
) -> None:
    """Values, mode and override survive a reload; times stored as ISO."""
    await set_number(hass, DAY_TEMP, 23)
    await set_number(hass, NIGHT_TEMP, 15.5)
    await set_number(hass, NIGHT_MAX, 22)
    await set_time(hass, DAY_START, "05:45")
    await set_time(hass, NIGHT_START, "23:30")
    await set_number(hass, MORNING_TEMP, 24)
    await set_number(hass, MORNING_DURATION, 60)
    await climate_call(hass, SERVICE_SET_HVAC_MODE, **{ATTR_HVAC_MODE: "heat_cool"})
    await climate_call(hass, SERVICE_SET_PRESET_MODE, **{ATTR_PRESET_MODE: "night"})

    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert entry.state is ConfigEntryState.LOADED

    stored = hass_storage[f"{DOMAIN}.{entry.entry_id}"]["data"]
    assert stored["day_temp"] == 23.0
    assert stored["night_temp"] == 15.5
    assert stored["night_temp_high"] == 22.0
    assert stored["day_temp_high"] == 25.0
    assert stored["day_start"] == "05:45:00"
    assert stored["night_start"] == "23:30:00"
    assert stored["morning_temp"] == 24.0
    assert stored["morning_temp_high"] == 25.0
    assert stored["morning_duration"] == 60
    assert stored["hvac_mode"] == "heat_cool"
    assert stored["override_period"] == "night"
    assert stored["override_until"].startswith("2026-01-15T23:30:00")

    state = hass.states.get(CLIMATE)
    assert state.state == HVACMode.HEAT_COOL
    assert state.attributes[ATTR_PRESET_MODE] == "night"
    assert state.attributes[ATTR_TARGET_TEMP_LOW] == 15.5
    assert state.attributes[ATTR_TARGET_TEMP_HIGH] == 22.0
    assert hass.states.get(DAY_TEMP).state == "23.0"
    assert hass.states.get(DAY_START).state == "05:45:00"
    assert hass.states.get(NIGHT_START).state == "23:30:00"
    assert hass.states.get(MORNING_TEMP).state == "24.0"
    assert hass.states.get(MORNING_DURATION).state == "60"


async def test_delayed_save(
    hass: HomeAssistant, entry: MockConfigEntry, hass_storage
) -> None:
    """A delayed save is flushed to storage on its own."""
    await set_number(hass, NIGHT_TEMP, 18.5)
    assert f"{DOMAIN}.{entry.entry_id}" not in hass_storage
    async_fire_time_changed(hass, dt_util.utcnow() + timedelta(seconds=10))
    await hass.async_block_till_done()
    assert hass_storage[f"{DOMAIN}.{entry.entry_id}"]["data"]["night_temp"] == 18.5


async def test_unload_and_remove_deletes_storage(
    hass: HomeAssistant, entry: MockConfigEntry, hass_storage
) -> None:
    """Removing the entry deletes its storage file."""
    await set_number(hass, DAY_TEMP, 24)
    assert await hass.config_entries.async_unload(entry.entry_id)
    assert entry.state is ConfigEntryState.NOT_LOADED
    key = f"{DOMAIN}.{entry.entry_id}"
    assert key in hass_storage

    await hass.config_entries.async_remove(entry.entry_id)
    await hass.async_block_till_done()
    assert key not in hass_storage


async def test_corrupt_storage_falls_back_to_defaults(
    hass: HomeAssistant, hass_storage
) -> None:
    """Broken stored values do not prevent setup."""
    config_entry = MockConfigEntry(domain=DOMAIN, title="Living room", data={})
    hass_storage[f"{DOMAIN}.{config_entry.entry_id}"] = {
        "version": 1,
        "key": f"{DOMAIN}.{config_entry.entry_id}",
        "data": {
            "day_temp": "warm",
            "day_start": "nope",
            "night_temp": 16,
            "hvac_mode": "dry",
            "override_period": "night",
            "override_until": "garbage",
        },
    }
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(DAY_TEMP).state == "21.0"
    assert hass.states.get(NIGHT_TEMP).state == "16.0"
    assert hass.states.get(DAY_START).state == "06:00:00"
    state = hass.states.get(CLIMATE)
    assert state.state == HVACMode.HEAT
    assert state.attributes["override"] is False


async def test_storage_from_0_3_0(hass: HomeAssistant, hass_storage) -> None:
    """Profiles stored before ranges existed get a maximum and heat_cool."""
    config_entry = MockConfigEntry(domain=DOMAIN, title="Living room", data={})
    hass_storage[f"{DOMAIN}.{config_entry.entry_id}"] = {
        "version": 1,
        "key": f"{DOMAIN}.{config_entry.entry_id}",
        "data": {
            "day_temp": 21,
            "night_temp": 24.5,
            "day_start": "08:00:00",
            "night_start": "23:00:00",
            "hvac_mode": "auto",
            "last_active_mode": "auto",
        },
    }
    config_entry.add_to_hass(hass)
    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()

    assert hass.states.get(CLIMATE).state == HVACMode.HEAT_COOL
    assert hass.states.get(DAY_TEMP).state == "21.0"
    assert hass.states.get(DAY_MAX).state == "25.0"
    # The default night maximum (24) would be below the stored minimum.
    assert hass.states.get(NIGHT_TEMP).state == "24.5"
    assert hass.states.get(NIGHT_MAX).state == "25.5"
    # No morning yet: off, with the day range.
    assert hass.states.get(MORNING_DURATION).state == "0"
    assert hass.states.get(MORNING_TEMP).state == "21.0"
    assert hass.states.get(MORNING_MAX).state == "25.0"


async def test_old_sensor_is_removed(hass: HomeAssistant) -> None:
    """The target temperature sensor from 0.1.0 is cleaned up."""
    config_entry = MockConfigEntry(domain=DOMAIN, title="Living room", data={})
    config_entry.add_to_hass(hass)
    entity_reg = er.async_get(hass)
    old = entity_reg.async_get_or_create(
        "sensor",
        DOMAIN,
        f"{config_entry.entry_id}_target_temperature",
        config_entry=config_entry,
    )

    assert await hass.config_entries.async_setup(config_entry.entry_id)
    await hass.async_block_till_done()
    assert entity_reg.async_get(old.entity_id) is None


async def test_card_is_served(
    hass: HomeAssistant, entry: MockConfigEntry, hass_client
) -> None:
    """The bundled dashboard card is reachable over HTTP."""
    client = await hass_client()
    response = await client.get("/heating_profile/heating-profile-card.js")
    assert response.status == 200
    assert "heating-profile-card" in await response.text()


async def test_upcoming_switch(
    hass: HomeAssistant, local_time, entry: MockConfigEntry
) -> None:
    """Next switch and the period after it, also with an override."""
    profile = entry.runtime_data.profile
    now = dt_util.utcnow()  # 12:00, day 06:00-22:00
    switch, period = profile.upcoming(now)
    assert dt_util.as_local(switch).hour == 22 and period == "night"
    assert profile.period_range("night") == (17.0, 24.0)
    # Forced night until 22:00: after it the schedule says night as well.
    profile.async_set_period("night", now)
    switch, period = profile.upcoming(now)
    assert dt_util.as_local(switch).hour == 22 and period == "night"
    # Equal start times: always night, no change ahead.
    await set_time(hass, DAY_START, "06:00")
    await set_time(hass, NIGHT_START, "06:00")
    switch, period = profile.upcoming(dt_util.utcnow())
    assert period == profile.period(dt_util.utcnow()) == "night"


async def press(hass: HomeAssistant, entity_id: str) -> None:
    await hass.services.async_call(
        "button", "press", {ATTR_ENTITY_ID: entity_id}, blocking=True
    )


async def test_start_day_and_night_buttons(
    hass: HomeAssistant, local_time, entry: MockConfigEntry
) -> None:
    """One-off early start of a period; pressing twice changes nothing."""
    local_time(5)  # night, day starts at 06:00 (back in time: no timer fires)
    await async_update_entity(hass, CLIMATE)
    assert hass.states.get(CLIMATE).attributes[ATTR_PRESET_MODE] == "night"

    await press(hass, START_DAY)
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs[ATTR_PRESET_MODE] == "day"
    assert attrs["override"] is True
    assert attrs["next_switch"].startswith("2026-01-15T06:00:00")
    # Pressed again: still day, still only until 06:00.
    await press(hass, START_DAY)
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs[ATTR_PRESET_MODE] == "day"
    assert attrs["next_switch"].startswith("2026-01-15T06:00:00")

    # The other button undoes it.
    await press(hass, START_NIGHT)
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs[ATTR_PRESET_MODE] == "night"
    assert attrs["override"] is False

    # Early day again; at 06:00 the schedule takes over with day.
    await press(hass, START_DAY)
    local_time(6)
    await async_update_entity(hass, CLIMATE)
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs[ATTR_PRESET_MODE] == "day"
    assert attrs["override"] is False
    assert attrs["next_switch"].startswith("2026-01-15T22:00:00")

    # Start day while it is day anyway: nothing happens.
    await press(hass, START_DAY)
    assert hass.states.get(CLIMATE).attributes["override"] is False

    # Early night in the evening, until the schedule's night at 22:00.
    local_time(21)
    await async_update_entity(hass, CLIMATE)
    await press(hass, START_NIGHT)
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs[ATTR_PRESET_MODE] == "night"
    assert attrs["next_switch"].startswith("2026-01-15T22:00:00")


# ----- morning --------------------------------------------------------------


async def enable_morning(hass: HomeAssistant, minutes: int = 60) -> None:
    """Morning boost: 23-26 °C for the first `minutes` of the day."""
    await set_number(hass, MORNING_TEMP, 23)
    await set_number(hass, MORNING_MAX, 26)
    await set_number(hass, MORNING_DURATION, minutes)


@pytest.mark.parametrize(
    ("hour", "minute", "period", "preset", "temp", "next_switch"),
    [
        (5, 59, "night", "night", 17.0, "06:00"),
        (6, 0, "morning", "day", 23.0, "07:00"),
        (6, 59, "morning", "day", 23.0, "07:00"),
        (7, 0, "day", "day", 21.0, "22:00"),
        (21, 59, "day", "day", 21.0, "22:00"),
        (22, 0, "night", "night", 17.0, "06:00"),
    ],
)
async def test_morning_period(
    hass: HomeAssistant,
    local_time,
    entry: MockConfigEntry,
    hour: int,
    minute: int,
    period: str,
    preset: str,
    temp: float,
    next_switch: str,
) -> None:
    """The first hour of the day uses the morning range; the preset says day."""
    await enable_morning(hass)
    local_time(hour, minute)
    await async_update_entity(hass, CLIMATE)

    attrs = hass.states.get(CLIMATE).attributes
    assert attrs["period"] == period
    assert attrs[ATTR_PRESET_MODE] == preset
    assert attrs[ATTR_TEMPERATURE] == temp
    assert attrs["next_switch"][11:16] == next_switch


async def test_morning_off_changes_nothing(
    hass: HomeAssistant, local_time, entry: MockConfigEntry
) -> None:
    """With duration 0 the morning range is never used."""
    await set_number(hass, MORNING_TEMP, 23)
    local_time(6)
    await async_update_entity(hass, CLIMATE)
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs["period"] == "day"
    assert attrs[ATTR_TEMPERATURE] == 21.0
    assert attrs["next_switch"].startswith("2026-01-15T22:00:00")


@pytest.mark.parametrize(
    ("hour", "minute", "period"),
    [
        (19, 59, "night"),
        (20, 0, "morning"),
        (20, 59, "morning"),
        (21, 0, "day"),
        (3, 59, "day"),
        (4, 0, "night"),
    ],
)
async def test_morning_with_day_crossing_midnight(
    hass: HomeAssistant,
    local_time,
    entry: MockConfigEntry,
    hour: int,
    minute: int,
    period: str,
) -> None:
    """Day 20:00-04:00: the morning is 20:00-21:00."""
    await set_time(hass, DAY_START, "20:00")
    await set_time(hass, NIGHT_START, "04:00")
    await enable_morning(hass)
    local_time(hour, minute)
    await async_update_entity(hass, CLIMATE)
    assert hass.states.get(CLIMATE).attributes["period"] == period


async def test_morning_longer_than_the_day(
    hass: HomeAssistant, local_time, entry: MockConfigEntry
) -> None:
    """Day 06:00-06:30 with a 60-min morning: morning until the night."""
    await set_time(hass, NIGHT_START, "06:30")
    await enable_morning(hass)
    local_time(6, 15)
    await async_update_entity(hass, CLIMATE)
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs["period"] == "morning"
    assert attrs["next_switch"].startswith("2026-01-15T06:30:00")
    local_time(6, 30)
    await async_update_entity(hass, CLIMATE)
    assert hass.states.get(CLIMATE).attributes["period"] == "night"


async def test_morning_minute_tick(
    hass: HomeAssistant, local_time, entry: MockConfigEntry
) -> None:
    """The end of the morning is picked up by the minute tick."""
    await set_time(hass, DAY_START, "12:30")
    await enable_morning(hass)
    await tick(hass, local_time, 12, 29)
    assert hass.states.get(CLIMATE).attributes["period"] == "night"
    await tick(hass, local_time, 12, 30)
    assert hass.states.get(CLIMATE).attributes["period"] == "morning"
    await tick(hass, local_time, 13, 29)
    assert hass.states.get(CLIMATE).attributes["period"] == "morning"
    await tick(hass, local_time, 13, 30)
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs["period"] == "day"
    assert attrs[ATTR_TEMPERATURE] == 21.0


async def test_morning_targets_edit_the_morning_range(
    hass: HomeAssistant, local_time, entry: MockConfigEntry
) -> None:
    """Changing the target during the morning changes the morning range."""
    await enable_morning(hass)
    local_time(6, 10)
    await async_update_entity(hass, CLIMATE)
    await climate_call(hass, SERVICE_SET_TEMPERATURE, **{ATTR_TEMPERATURE: 23.5})
    assert hass.states.get(MORNING_TEMP).state == "23.5"
    assert hass.states.get(DAY_TEMP).state == "21.0"


async def test_start_day_skips_the_morning(
    hass: HomeAssistant, local_time, entry: MockConfigEntry
) -> None:
    """Start day now in the morning: day until the night starts."""
    await enable_morning(hass)
    local_time(6, 10)
    await async_update_entity(hass, CLIMATE)

    await press(hass, START_DAY)
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs["period"] == "day"
    assert attrs[ATTR_TEMPERATURE] == 21.0
    assert attrs["override"] is True
    assert attrs["next_switch"].startswith("2026-01-15T22:00:00")

    # The day preset again (it showed day all along) changes nothing more.
    await climate_call(hass, SERVICE_SET_PRESET_MODE, **{ATTR_PRESET_MODE: "day"})
    assert hass.states.get(CLIMATE).attributes["period"] == "day"

    # Night in the morning is night, until the night starts anyway.
    await press(hass, START_NIGHT)
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs["period"] == "night"
    assert attrs[ATTR_TEMPERATURE] == 17.0
    assert attrs["next_switch"].startswith("2026-01-15T22:00:00")


async def test_early_day_then_morning(
    hass: HomeAssistant, local_time, entry: MockConfigEntry
) -> None:
    """Day started early at 05:00: at 06:00 the scheduled morning follows."""
    await enable_morning(hass)
    local_time(5)
    await async_update_entity(hass, CLIMATE)
    await press(hass, START_DAY)
    assert hass.states.get(CLIMATE).attributes["period"] == "day"
    local_time(6)
    await async_update_entity(hass, CLIMATE)
    attrs = hass.states.get(CLIMATE).attributes
    assert attrs["period"] == "morning"
    assert attrs["override"] is False


async def test_upcoming_includes_the_morning(
    hass: HomeAssistant, local_time, entry: MockConfigEntry
) -> None:
    """At night the next period is the morning; in it, the day."""
    await enable_morning(hass)
    profile = entry.runtime_data.profile
    local_time(5)
    switch, period = profile.upcoming(dt_util.utcnow())
    assert dt_util.as_local(switch).hour == 6 and period == "morning"
    local_time(6, 30)
    switch, period = profile.upcoming(dt_util.utcnow())
    assert dt_util.as_local(switch).hour == 7 and period == "day"
    # Manual overrides still last until the next day/night switch.
    assert dt_util.as_local(profile.next_switch(dt_util.utcnow())).hour == 22


async def set_holiday(hass: HomeAssistant, on: bool) -> None:
    await hass.services.async_call(
        "switch",
        "turn_on" if on else "turn_off",
        {ATTR_ENTITY_ID: HOLIDAY},
        blocking=True,
    )


async def test_holiday_mode_replaces_the_profile(
    hass: HomeAssistant, entry: MockConfigEntry, local_time
) -> None:
    """Heat to 16 °C day and night; afterwards everything is as before."""
    await climate_call(hass, SERVICE_SET_HVAC_MODE, hvac_mode=HVACMode.HEAT_COOL)
    before = hass.states.get(CLIMATE)
    assert before.attributes["holiday"] is False
    assert hass.states.get(HOLIDAY).state == "off"
    assert hass.states.get(HOLIDAY_TEMP).state == "16.0"

    await set_holiday(hass, True)
    for hour in (12, 23):
        await tick(hass, local_time, hour)
        state = hass.states.get(CLIMATE)
        assert state.state == HVACMode.HEAT
        assert state.attributes[ATTR_TEMPERATURE] == 16.0
        assert state.attributes[ATTR_TARGET_TEMP_LOW] is None
        assert state.attributes["hvac_modes"] == [HVACMode.HEAT, HVACMode.OFF]
        assert state.attributes["holiday"] is True
        assert state.attributes["day_temp"] == 21.0  # stored, not in use

    await tick(hass, local_time, 12)
    await set_holiday(hass, False)
    assert hass.states.get(CLIMATE).attributes == before.attributes
    assert hass.states.get(CLIMATE).state == HVACMode.HEAT_COOL


async def test_holiday_targets_edit_the_holiday_minimum(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Target changes don't touch the profile's own temperatures."""
    data = entry.runtime_data.profile
    await set_holiday(hass, True)
    await climate_call(hass, SERVICE_SET_TEMPERATURE, temperature=15.5)
    assert hass.states.get(HOLIDAY_TEMP).state == "15.5"
    await set_number(hass, HOLIDAY_TEMP, 17)
    assert hass.states.get(CLIMATE).attributes[ATTR_TEMPERATURE] == 17.0
    await hass.services.async_call(
        DOMAIN,
        SERVICE_SET_PROFILE,
        {ATTR_ENTITY_ID: CLIMATE, "holiday_temperature": 14, "holiday": False},
        blocking=True,
    )
    assert (data.holiday, data.holiday_temp) == (False, 14.0)
    assert (data.day_temp, data.day_temp_high) == (21.0, 25.0)


async def test_holiday_mode_keeps_the_stored_mode(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """Off works in holiday mode, cool doesn't, and the old mode comes back."""
    await climate_call(hass, SERVICE_SET_HVAC_MODE, hvac_mode=HVACMode.COOL)
    await set_holiday(hass, True)
    assert hass.states.get(CLIMATE).state == HVACMode.HEAT
    for service, data in (
        (SERVICE_SET_HVAC_MODE, {}),
        (SERVICE_SET_TEMPERATURE, {ATTR_TEMPERATURE: 20}),
    ):
        with pytest.raises(ServiceValidationError):
            await climate_call(hass, service, hvac_mode=HVACMode.COOL, **data)
    assert hass.states.get(HOLIDAY_TEMP).state == "16.0"
    await climate_call(hass, SERVICE_SET_HVAC_MODE, hvac_mode=HVACMode.HEAT)
    assert entry.runtime_data.profile.hvac_mode == "cool"
    await climate_call(hass, SERVICE_TURN_OFF)
    assert hass.states.get(CLIMATE).state == HVACMode.OFF
    await climate_call(hass, SERVICE_SET_HVAC_MODE, hvac_mode=HVACMode.HEAT)
    assert hass.states.get(CLIMATE).state == HVACMode.HEAT
    await set_holiday(hass, False)
    assert hass.states.get(CLIMATE).state == HVACMode.COOL


async def test_holiday_mode_leaves_off_alone(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """A profile that is off stays off."""
    await climate_call(hass, SERVICE_TURN_OFF)
    await set_holiday(hass, True)
    assert hass.states.get(CLIMATE).state == HVACMode.OFF
    await set_holiday(hass, False)
    assert hass.states.get(CLIMATE).state == HVACMode.OFF


async def test_holiday_mode_survives_a_reload(
    hass: HomeAssistant, entry: MockConfigEntry
) -> None:
    """The switch and its minimum are stored."""
    await set_holiday(hass, True)
    await set_number(hass, HOLIDAY_TEMP, 15)
    assert await hass.config_entries.async_reload(entry.entry_id)
    await hass.async_block_till_done()
    assert hass.states.get(HOLIDAY).state == "on"
    assert hass.states.get(CLIMATE).attributes[ATTR_TEMPERATURE] == 15.0
