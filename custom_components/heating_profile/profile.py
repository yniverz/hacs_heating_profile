"""Settings and schedule logic of one heating profile."""

from __future__ import annotations

from collections.abc import Callable
from datetime import datetime, time, timedelta
from typing import Any

from homeassistant.core import CALLBACK_TYPE, HomeAssistant, callback
from homeassistant.helpers.storage import Store
from homeassistant.util import dt as dt_util

from .const import (
    DEFAULT_DAY_START,
    DEFAULT_DAY_TEMP,
    DEFAULT_DAY_TEMP_HIGH,
    DEFAULT_HOLIDAY_TEMP,
    DEFAULT_HVAC_MODE,
    DEFAULT_MORNING_DURATION,
    DEFAULT_NIGHT_START,
    DEFAULT_NIGHT_TEMP,
    DEFAULT_NIGHT_TEMP_HIGH,
    DOMAIN,
    HVAC_MODE_HEAT,
    HVAC_MODE_OFF,
    HVAC_MODES,
    LEGACY_HVAC_MODES,
    MAX_MORNING_DURATION,
    MAX_TEMP,
    MIN_RANGE,
    MIN_TEMP,
    PERIOD_DAY,
    PERIOD_MORNING,
    PERIOD_NIGHT,
    SAVE_DELAY,
    STORAGE_VERSION,
)


def storage_key(entry_id: str) -> str:
    """Return the storage key of an entry."""
    return f"{DOMAIN}.{entry_id}"


def is_day(now: time, day_start: time, night_start: time) -> bool:
    """Return True if `now` falls in [day_start, night_start).

    Handles day ranges that cross midnight (day_start > night_start).
    An empty range (day_start == night_start) is always night.
    """
    if day_start <= night_start:
        return day_start <= now < night_start
    return now >= day_start or now < night_start


def _seconds(value: time) -> int:
    return value.hour * 3600 + value.minute * 60 + value.second


def in_morning(now: time, day_start: time, duration_min: int) -> bool:
    """Return True if `now` is within the first `duration_min` minutes after
    `day_start` (also across midnight). Only meaningful during the day."""
    if duration_min <= 0:
        return False
    since = (_seconds(now) - _seconds(day_start)) % 86400
    return since < duration_min * 60


def _parse_duration(value: Any) -> int:
    try:
        minutes = int(value)
    except (TypeError, ValueError):
        return DEFAULT_MORNING_DURATION
    return min(max(minutes, 0), MAX_MORNING_DURATION)


def _parse_time(value: Any, default: time) -> time:
    try:
        return time.fromisoformat(value)
    except (TypeError, ValueError):
        return default


def _parse_float(value: Any, default: float) -> float:
    try:
        return float(value)
    except (TypeError, ValueError):
        return default


def _parse_mode(value: Any) -> str | None:
    value = LEGACY_HVAC_MODES.get(value, value)
    return value if value in HVAC_MODES else None


# (minimum, maximum) attribute names per period.
RANGE_KEYS = {
    PERIOD_DAY: ("day_temp", "day_temp_high"),
    PERIOD_NIGHT: ("night_temp", "night_temp_high"),
    PERIOD_MORNING: ("morning_temp", "morning_temp_high"),
}


class HeatingProfileData:
    """Holds the settings of one heating profile and persists them."""

    def __init__(self, hass: HomeAssistant, entry_id: str) -> None:
        """Initialize with defaults."""
        self._store: Store[dict[str, Any]] = Store(
            hass, STORAGE_VERSION, storage_key(entry_id)
        )
        self._listeners: list[CALLBACK_TYPE] = []
        # Comfort range per period: heating aims for the minimum (day_temp,
        # night_temp), cooling for the maximum (*_high).
        self.day_temp: float = DEFAULT_DAY_TEMP
        self.night_temp: float = DEFAULT_NIGHT_TEMP
        self.day_temp_high: float = DEFAULT_DAY_TEMP_HIGH
        self.night_temp_high: float = DEFAULT_NIGHT_TEMP_HIGH
        # Range of the first minutes of the day (morning_duration, 0 = off).
        self.morning_temp: float = DEFAULT_DAY_TEMP
        self.morning_temp_high: float = DEFAULT_DAY_TEMP_HIGH
        self.morning_duration: int = DEFAULT_MORNING_DURATION
        self.day_start: time = DEFAULT_DAY_START
        self.night_start: time = DEFAULT_NIGHT_START
        self.hvac_mode: str = DEFAULT_HVAC_MODE
        # Mode restored by turn_on after the profile was switched off.
        self.last_active_mode: str = DEFAULT_HVAC_MODE
        # Holiday mode: only heats, to holiday_temp around the clock. The
        # settings above stay stored and apply again afterwards.
        self.holiday: bool = False
        self.holiday_temp: float = DEFAULT_HOLIDAY_TEMP
        # Manual day/night override, valid until the next scheduled switch.
        self.override_period: str | None = None
        self.override_until: datetime | None = None

    async def async_load(self) -> None:
        """Load stored values, falling back to defaults."""
        stored = await self._store.async_load() or {}
        self.day_temp = _parse_float(stored.get("day_temp"), DEFAULT_DAY_TEMP)
        self.night_temp = _parse_float(stored.get("night_temp"), DEFAULT_NIGHT_TEMP)
        self.day_temp_high = _parse_float(
            stored.get("day_temp_high"), DEFAULT_DAY_TEMP_HIGH
        )
        self.night_temp_high = _parse_float(
            stored.get("night_temp_high"), DEFAULT_NIGHT_TEMP_HIGH
        )
        # Profiles from before 0.15.0 have no morning: it starts as a copy of
        # the day range.
        self.morning_temp = _parse_float(stored.get("morning_temp"), self.day_temp)
        self.morning_temp_high = _parse_float(
            stored.get("morning_temp_high"), self.day_temp_high
        )
        self.morning_duration = _parse_duration(stored.get("morning_duration"))
        # Profiles from before 0.4.0 have no maximum; the default may sit
        # below a stored minimum.
        self._keep_min_range(set())
        self.day_start = _parse_time(stored.get("day_start"), DEFAULT_DAY_START)
        self.night_start = _parse_time(stored.get("night_start"), DEFAULT_NIGHT_START)
        if mode := _parse_mode(stored.get("hvac_mode")):
            self.hvac_mode = mode
        if (mode := _parse_mode(stored.get("last_active_mode"))) and (
            mode != HVAC_MODE_OFF
        ):
            self.last_active_mode = mode
        self.holiday = stored.get("holiday") is True
        self.holiday_temp = min(
            max(
                _parse_float(stored.get("holiday_temp"), DEFAULT_HOLIDAY_TEMP), MIN_TEMP
            ),
            MAX_TEMP,
        )
        until = stored.get("override_until")
        until = dt_util.parse_datetime(until) if isinstance(until, str) else None
        if stored.get("override_period") in (PERIOD_DAY, PERIOD_NIGHT) and until:
            self.override_period = stored["override_period"]
            self.override_until = until

    @callback
    def _as_dict(self) -> dict[str, Any]:
        return {
            "day_temp": self.day_temp,
            "night_temp": self.night_temp,
            "day_temp_high": self.day_temp_high,
            "night_temp_high": self.night_temp_high,
            "morning_temp": self.morning_temp,
            "morning_temp_high": self.morning_temp_high,
            "morning_duration": self.morning_duration,
            "day_start": self.day_start.isoformat(),
            "night_start": self.night_start.isoformat(),
            "hvac_mode": self.hvac_mode,
            "last_active_mode": self.last_active_mode,
            "holiday": self.holiday,
            "holiday_temp": self.holiday_temp,
            "override_period": self.override_period,
            "override_until": (
                self.override_until.isoformat() if self.override_until else None
            ),
        }

    @callback
    def _async_changed(self) -> None:
        self._store.async_delay_save(self._as_dict, SAVE_DELAY)
        for listener in list(self._listeners):
            listener()

    @callback
    def async_update(self, **changes: Any) -> None:
        """Change settings, schedule a save and notify listeners."""
        for key, value in changes.items():
            if key.startswith("_") or not hasattr(self, key):
                raise AttributeError(key)
            setattr(self, key, value)
        self._keep_min_range(set(changes))
        self.morning_duration = _parse_duration(self.morning_duration)
        if "day_start" in changes or "night_start" in changes:
            # The override was bound to the old schedule.
            self.override_period = self.override_until = None
        if self.hvac_mode != HVAC_MODE_OFF:
            self.last_active_mode = self.hvac_mode
        self._async_changed()

    def _keep_min_range(self, changed: set[str]) -> None:
        """Keep maximum - minimum >= MIN_RANGE for every period.

        The value that was just changed wins; the other one is pushed away.
        """
        for low_key, high_key in RANGE_KEYS.values():
            low, high = getattr(self, low_key), getattr(self, high_key)
            if high - low >= MIN_RANGE:
                continue
            if high_key in changed and low_key not in changed:
                low = max(MIN_TEMP, high - MIN_RANGE)
                high = low + MIN_RANGE
            else:
                high = min(MAX_TEMP, low + MIN_RANGE)
                low = high - MIN_RANGE
            setattr(self, low_key, low)
            setattr(self, high_key, high)

    async def async_flush(self) -> None:
        """Write the current values to disk immediately."""
        await self._store.async_save(self._as_dict())

    @callback
    def async_add_listener(self, listener: CALLBACK_TYPE) -> Callable[[], None]:
        """Register a listener; returns a function that removes it."""
        self._listeners.append(listener)

        @callback
        def remove() -> None:
            self._listeners.remove(listener)

        return remove

    def scheduled_period(self, now: datetime) -> str:
        """Return the period the schedule defines at `now`.

        The morning is the start of the day: its first morning_duration
        minutes (the whole day if that is shorter).
        """
        local = dt_util.as_local(now).time()
        if not is_day(local, self.day_start, self.night_start):
            return PERIOD_NIGHT
        if in_morning(local, self.day_start, self.morning_duration):
            return PERIOD_MORNING
        return PERIOD_DAY

    def override_active(self, now: datetime) -> bool:
        """Return True if a manual override applies at `now`."""
        return (
            self.override_period is not None
            and self.override_until is not None
            and now < self.override_until
        )

    def period(self, now: datetime) -> str:
        """Return the effective period at `now`, including overrides.

        day, night or morning; an override is always day or night.
        """
        if self.override_active(now):
            assert self.override_period is not None
            return self.override_period
        return self.scheduled_period(now)

    @property
    def effective_mode(self) -> str:
        """The mode that applies: the stored one, only heat in holiday mode.

        Off stays off in holiday mode.
        """
        if self.holiday and self.hvac_mode != HVAC_MODE_OFF:
            return HVAC_MODE_HEAT
        return self.hvac_mode

    def target_range(self, now: datetime) -> tuple[float, float]:
        """Return (minimum, maximum) that apply at `now`.

        In holiday mode the maximum only tells when it is warm outside
        compared to the room (nothing cools).
        """
        if self.holiday:
            return self.holiday_temp, self.holiday_temp + MIN_RANGE
        return self.period_range(self.period(now))

    def period_range(self, period: str) -> tuple[float, float]:
        """Return (minimum, maximum) of a period."""
        low_key, high_key = RANGE_KEYS[period]
        return getattr(self, low_key), getattr(self, high_key)

    def upcoming(self, now: datetime) -> tuple[datetime, str]:
        """When the effective period changes next, and the period after it.

        With a manual override that is its end; the period after it can be
        the same as the current one (then nothing changes).
        """
        if self.override_active(now) and self.override_until is not None:
            switch = self.override_until
        else:
            switch = self.next_change(now)
        return switch, self.scheduled_period(switch)

    def _next_at(self, now: datetime, start: time) -> datetime:
        local = dt_util.as_local(now)
        candidate = datetime.combine(local.date(), start, local.tzinfo)
        if candidate <= local:
            candidate = datetime.combine(
                local.date() + timedelta(days=1), start, local.tzinfo
            )
        return candidate

    def next_switch(self, now: datetime) -> datetime:
        """Return the next time the schedule switches between day and night.

        Manual overrides last until then (the end of the morning doesn't
        count: forcing day in the morning skips the rest of it).
        """
        return min(
            self._next_at(now, start) for start in (self.day_start, self.night_start)
        )

    def next_change(self, now: datetime) -> datetime:
        """Return the next time the scheduled period changes, morning end included."""
        switch = self.next_switch(now)
        if self.morning_duration <= 0:
            return switch
        end = (
            datetime.combine(datetime.min, self.day_start)
            + timedelta(minutes=self.morning_duration)
        ).time()
        morning_end = self._next_at(now, end)
        # Only if the morning really ends into day then (not when the day
        # is shorter than the morning).
        if (
            morning_end < switch
            and self.scheduled_period(morning_end - timedelta(seconds=1))
            == PERIOD_MORNING
            and self.scheduled_period(morning_end) == PERIOD_DAY
        ):
            return morning_end
        return switch

    @callback
    def async_set_period(self, period: str, now: datetime) -> None:
        """Force day or night until the next day/night switch.

        Day in the morning ends the morning early.
        """
        if period == self.scheduled_period(now):
            self.override_period = self.override_until = None
        else:
            self.override_period = period
            self.override_until = self.next_switch(now)
        self._async_changed()

    @callback
    def async_set_active_range(
        self, now: datetime, low: float | None = None, high: float | None = None
    ) -> None:
        """Change minimum and/or maximum of the period that is active at `now`.

        In holiday mode that is the holiday minimum (there is no maximum).
        """
        if self.holiday:
            if low is not None:
                self.async_update(holiday_temp=low)
            return
        low_key, high_key = RANGE_KEYS[self.period(now)]
        changes = {low_key: low, high_key: high}
        self.async_update(**{k: v for k, v in changes.items() if v is not None})

    @callback
    def async_expire_override(self, now: datetime) -> None:
        """Drop an override whose time has passed."""
        if self.override_period is not None and not self.override_active(now):
            self.override_period = self.override_until = None
            self._store.async_delay_save(self._as_dict, SAVE_DELAY)
