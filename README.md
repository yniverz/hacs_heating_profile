# Heating Profile

[![HACS Custom](https://img.shields.io/badge/HACS-Custom-41BDF5.svg)](https://hacs.xyz/docs/faq/custom_repositories)
[![Validate](https://github.com/yniverz/hacs_heating_profile/actions/workflows/validate.yml/badge.svg)](https://github.com/yniverz/hacs_heating_profile/actions/workflows/validate.yml)
[![Tests](https://github.com/yniverz/hacs_heating_profile/actions/workflows/tests.yml/badge.svg)](https://github.com/yniverz/hacs_heating_profile/actions/workflows/tests.yml)

A virtual thermostat per room: one device with a **climate entity** that holds
a day and a night **temperature range** (minimum and maximum), the times when
day and night start, and a Heat / Cool / Auto (range) / Off mode. An optional
**morning** range applies in the first minutes of the day, e.g. a short warm
boost after the night. A **holiday mode** switch replaces all of that with one
low minimum while you're away. It comes with its own **dashboard card**.

On its own it only stores the values (they survive restarts) and shows the
range that applies right now, so your automations can drive thermostats or
TRVs. Optionally it drives an **air conditioner** itself: pick a room sensor
and the AC under *Configure* and it keeps the room in the range, see
[Climate control](#climate-control).

## Installation

### HACS (custom repository)

1. In Home Assistant open **HACS**.
2. Open the menu (⋮, top right) → **Custom repositories**.
3. Add `https://github.com/yniverz/hacs_heating_profile` with type **Integration**.
4. Search for **Heating Profile**, open it and click **Download**.
5. Restart Home Assistant.

### Manual

1. Download the latest release (or clone this repository).
2. Copy `custom_components/heating_profile` into the `custom_components`
   folder of your Home Assistant configuration directory, so you end up with
   `<config>/custom_components/heating_profile/manifest.json`.
3. Restart Home Assistant.

## Setup

**Settings → Devices & services → Add integration → Heating Profile.**
The only field is the name (default `Heating profile`). Add one entry per room,
e.g. `Living room`, `Bedroom`.

## The dashboard card

The card is installed with the integration. You don't need to add a resource
yourself. Edit a dashboard → **Add card** → search for **Heating Profile** and
pick the room. Or use YAML:

```yaml
type: custom:heating-profile-card
entity: climate.living_room
name: Living room   # optional
```

The card shows:

- **A dial** with the active target: the minimum in Heat, the maximum in Cool,
  the whole range in Auto and Off. − / + changes the current period's
  minimum, maximum or moves the whole range, respectively.
- **A Day / Night badge**. Tap it to switch to the other period until the next
  scheduled switch ("Manual until 22:00").
- **Heat, Cool, Auto (range) and Off** buttons.
- **A suitcase button** (top right) for [holiday mode](#holiday-mode). While it
  is on, the dial shows the holiday minimum (− / + change it), only Heat and
  Off are offered, and the rows below are dimmed.
- **Day, Morning and Night rows**, each with its minimum and maximum (− / +);
  Day and Night with their start time, Morning with its duration in minutes
  (0 = off, the row is dimmed). The end of the range the current mode doesn't
  use is dimmed.

If the card doesn't show up right after installing or updating, reload the
browser page (on the mobile app: Settings → Companion app → Debugging →
Reset frontend cache).

The climate entity also works with the built-in **Thermostat** card, voice
assistants and anything else that understands climate entities.

## Entities

Each entry creates one device (manufacturer *Custom*, model *Heating profile*).
Entity IDs come from the name; for a profile called `Living room`:

| Entity | Default | Notes |
| --- | --- | --- |
| `climate.living_room` | Heat, 21.0 °C | the main entity (see below) |
| `number.living_room_day_minimum` | 21.0 °C | configuration, 5–30 °C, step 0.5 |
| `number.living_room_day_maximum` | 25.0 °C | configuration, 5–30 °C, step 0.5 |
| `number.living_room_night_minimum` | 17.0 °C | configuration, 5–30 °C, step 0.5 |
| `number.living_room_night_maximum` | 24.0 °C | configuration, 5–30 °C, step 0.5 |
| `number.living_room_morning_minimum` | day minimum | configuration, 5–30 °C, step 0.5 |
| `number.living_room_morning_maximum` | day maximum | configuration, 5–30 °C, step 0.5 |
| `number.living_room_morning_duration` | 0 min | configuration, 0–240 min, step 5; 0 = no morning |
| `number.living_room_holiday_minimum` | 16.0 °C | configuration, 5–30 °C, step 0.5 |
| `switch.living_room_holiday_mode` | off | see [Holiday mode](#holiday-mode) |
| `time.living_room_day_starts` | 06:00 | configuration |
| `time.living_room_night_starts` | 22:00 | configuration |
| `button.living_room_start_day_now` | | day from now until the next scheduled switch (see below) |
| `button.living_room_start_night_now` | | night from now until the next scheduled switch |

Minimum and maximum always stay at least 1 °C apart: if you move one past the
other, the other one is pushed along.

**Start day now / Start night now** are for one-off changes, e.g. you are up
early: *Start day now* at 05:00 gives the day range until 06:00, then the
schedule carries on with day as usual. Pressing it again, or while that period
is active anyway, changes nothing; the other button cancels it. It is the same
as choosing the preset (or tapping the Day/Night badge on the card), and like
any change of yours it lets the climate control start heating/cooling at once.

### Morning

The morning is the start of the day with its own range: with *Morning
duration* 60 and day starting at 08:00, 08:00–09:00 uses the morning range and
09:00–22:00 the day range. In winter set the morning minimum above the day
minimum for a short warm boost after getting up; in summer a lower morning
maximum cools a bit more first. It is off (0 min) until you set a duration;
the morning range starts as a copy of the day range.

- `period` is `morning` then, the preset stays `day` (the morning is part of
  the day). Changing the target during the morning changes the morning range.
- *Start day now* (or the `day` preset) during the morning skips the rest of
  it: day until the night starts. *Start night now* gives night until then.
- A day started early by hand (e.g. *Start day now* at 05:00 with day at
  06:00) is followed by the scheduled morning at 06:00.
- If the day is shorter than the morning, the morning lasts until the night.
- Automations that wait for `period` to become `day` fire at the end of the
  morning while it is on; use `to: [morning, day]` or the preset for the start
  of the day.

### Holiday mode

While `switch.living_room_holiday_mode` is on, the profile only heats, to the
*Holiday minimum* (16 °C) around the clock: no day, morning or night range, and
never cooling. Your temperatures, times and mode stay stored and apply again
when you switch it off. It survives restarts.

- The climate entity shows `heat` with the holiday minimum as its target, so
  automations that follow it need no change. Changing the target changes the
  holiday minimum. Only `heat` and `off` are available.
- **Off stays off:** a profile that is off doesn't heat in holiday mode either.
- With a [climate control](#climate-control), the control works as usual (start
  and hold margins, waiting for sun or warmth, protection, learned offset, anti
  short cycle) with these differences: the AC is **switched off** instead of
  running *Mode while neutral* (fan only), also in the rests of the anti short
  cycle, whatever *Rest with fan only* says; there is no look-ahead and no *Fan
  after heating/cooling*. "Warm outside" is measured from the holiday minimum +
  1 °C. Switching it on ends a running heat or cool mode at once if the room is
  warm enough.
- `period`, the preset and `next_switch` keep following the schedule.

It is one switch per profile. For the whole home, put them in a group, and
switch it off some hours before you're back, e.g. with an automation:

```yaml
automation:
  - alias: "Back from holiday"
    triggers:
      - trigger: time
        at: input_datetime.holiday_ends   # date and time
    actions:
      - action: switch.turn_off
        target:
          entity_id: switch.living_room_holiday_mode
```

The ten settings entities are **configuration entities**. They appear under
the device's *Configuration* section and are left out of auto-generated
dashboards, but automations can still use them.

### Climate entity

- **State / HVAC mode:** `heat`, `cool`, `heat_cool` (shown as *Auto* in the
  card) or `off`: heat up to the minimum, cool down to the maximum, or keep
  the room inside the range with either. Without a climate control it's only
  stored and your automations decide what it means; with one, the control
  acts on it (see [Climate control](#climate-control)). Turning it on again
  restores the last mode (heat, cool or heat_cool).
- **Period:** day between *Day starts* and *Night starts*, otherwise night;
  `morning` in the first *Morning duration* minutes of the day (see
  [Morning](#morning)). The day range may cross midnight (e.g. day 20:00 →
  night 04:00). If both times are equal, it is always night.
- **Target:** follows the mode and the current period.

  | Mode | `temperature` | `target_temp_low` / `target_temp_high` |
  | --- | --- | --- |
  | `heat` | minimum | – |
  | `cool` | maximum | – |
  | `heat_cool` | – | minimum / maximum (the Thermostat card shows two handles) |
  | `off` | – | – |

  Changing the target (from the card, the Thermostat card or
  `climate.set_temperature`) changes the **current** period: `temperature`
  sets the minimum (heat, off) or the maximum (cool), or centers the range on
  it (heat_cool); `target_temp_low` / `target_temp_high` set both ends.
- **Preset:** `day` or `night`, always the current period. Choosing the other
  preset forces it until the next scheduled switch. After that the schedule
  takes over again. Choosing the scheduled period again cancels the override.
  Changing a start time also cancels it.
- It re-evaluates at the start of every minute and immediately when a setting
  changes.

| Attribute | Example | |
| --- | --- | --- |
| `current_temperature` | `21.4` | the climate control's room sensor (empty without a control) |
| `temperature` | `21.0` | active target in heat/cool (standard climate attribute) |
| `target_temp_low` / `target_temp_high` | `21.0` / `25.0` | active range in heat_cool (standard climate attributes) |
| `preset_mode` | `day` | standard climate attribute |
| `period` | `day` / `night` / `morning` | same as the preset, except in the morning (preset `day`) |
| `day_temp` / `day_temp_high` | `21.0` / `25.0` | day minimum / maximum, in every mode |
| `night_temp` / `night_temp_high` | `17.0` / `24.0` | night minimum / maximum, in every mode |
| `morning_temp` / `morning_temp_high` | `23.0` / `25.0` | morning minimum / maximum, in every mode |
| `morning_duration` | `60` | minutes of the morning, `0` = off |
| `day_start` | `06:00:00` | |
| `night_start` | `22:00:00` | |
| `holiday` / `holiday_temp` | `false` / `16.0` | holiday mode, and its minimum |
| `override` | `false` | `true` while a manual day/night override is active |
| `next_switch` | `2026-01-15T22:00:00+01:00` | when the period changes next (also the end of the morning) |

## Actions

Besides the standard climate actions (`climate.set_temperature`,
`climate.set_hvac_mode`, `climate.set_preset_mode`, `climate.turn_on` /
`turn_off`) there is one action to change several settings at once. Every
field is optional:

```yaml
action: heating_profile.set_profile
target:
  entity_id: climate.living_room
data:
  day_temperature: 21.5        # day minimum
  day_temperature_high: 25     # day maximum
  night_temperature: 17
  night_temperature_high: 23
  morning_temperature: 23      # morning minimum
  morning_temperature_high: 25
  morning_duration: 60         # minutes, 0 = off
  day_start: "06:30"
  night_start: "22:30"
  holiday: false               # holiday mode on/off
  holiday_temperature: 16      # holiday minimum
```

The configuration entities work too: `number.set_value` and `time.set_value`.

## Automation examples

Follow the profile with a real thermostat (heat/cool/off):

```yaml
automation:
  - alias: "Living room: follow heating profile"
    triggers:
      # Without to/from this fires on mode and attribute (target) changes.
      - trigger: state
        entity_id: climate.living_room
    conditions:
      - condition: state
        entity_id: climate.living_room
        state: [heat, cool, "off"]
    actions:
      - action: climate.set_hvac_mode
        target:
          entity_id: climate.living_room_trv
        data:
          hvac_mode: "{{ states('climate.living_room') }}"
      - if: "{{ not is_state('climate.living_room', 'off') }}"
        then:
          - action: climate.set_temperature
            target:
              entity_id: climate.living_room_trv
            data:
              temperature: "{{ state_attr('climate.living_room', 'temperature') }}"
```

In `heat_cool`, read the range of the current period with
`state_attr('climate.living_room', 'target_temp_low')` and `'target_temp_high'`
and decide yourself whether to heat, cool or do nothing.

React to the switch between day and night:

```yaml
automation:
  - alias: "Bedroom: night starts"
    triggers:
      - trigger: state
        entity_id: climate.bedroom
        attribute: period
        to: "night"
    actions:
      - action: notify.notify
        data:
          message: "Bedroom switched to {{ state_attr('climate.bedroom', 'night_temp') }} °C"
```

Templates:

```jinja
{{ state_attr('climate.living_room', 'period') }}              {# day / night #}
{{ is_state_attr('climate.living_room', 'period', 'day') }}    {# true / false #}
{{ state_attr('climate.living_room', 'temperature') }}         {# target in heat/cool #}
{{ state_attr('climate.living_room', 'target_temp_low') }}     {# minimum in heat_cool #}
{{ is_state('climate.living_room', 'heat') }}                  {# heating mode? #}
```

Weekend lie-in from an automation:

```yaml
action: heating_profile.set_profile
target:
  entity_id: climate.living_room
data:
  day_start: "{{ '08:00' if now().weekday() >= 5 else '06:00' }}"
```

## Climate control

**Settings → Devices & services → Heating Profile → Configure** (per profile).

### Sources

| Field | |
| --- | --- |
| Room temperature sensor | The control decides on this sensor: when to start, what to hold, when to stop. Required. |
| Air temperature sensor | Optional second sensor, e.g. the air temperature when the room sensor is a surface or felt temperature. Outside the range it also starts heat/cool, see below. |
| Presence | Optional: person, device tracker (e.g. your phone), occupancy/presence sensor or zone. While away, the air temperature sensor is ignored, see below. |
| Air conditioner | Climate entity that gets the commands. Required. |
| AC power sensor | Shows whether the AC works and how hard (leaving a mode, learning). This or the compressor sensor is required. |
| Compressor running sensor | Used instead of the power sensor if that isn't set; for the fan mode it is used first. |
| Indoor fan speed sensor | Optional (e.g. fan RPM): the fan mode for a stopped compressor is only set once the fan has stopped. |
| Use the weather forecast | Hourly Open-Meteo forecast for the Home Assistant location (no API key). |

Leave room sensor and AC empty to turn the control off again; its entities
are removed, the other settings are kept.

### How it works

The control works in two layers and lets the AC modulate by itself:

**1. Mode (neutral / heat / cool), changed rarely.** Neutral runs the idle
mode (e.g. fan only, silent). Optionally, right after heat or cool mode it
first gets *Fan after heating/cooling* (e.g. low) for a few minutes, then its
normal fan; this also applies to the fan-only rests of the anti short cycle.
Off by default (0 min).

| Profile mode | Modes used |
| --- | --- |
| Auto (range) | heat below, cool above the range, neutral in between |
| Heat / Cool | only heat / only cool |
| Off | the AC is switched off |

- **Neutral → heat** when the room (10-min average) reaches the minimum +
  0.1 °C. Two exceptions:
  - **Warm outside:** if it stays above the range's maximum + 1 °C for the
    whole next hour, heat mode only starts at the hard limit (minimum −
    1.5 °C), however long that takes — you'd rather have it cooler when it's
    that warm outside.
  - **Sun coming** (≥ 250 W/m² in the next hour): it waits at most 60 min,
    and not while the room falls 0.3 °C per 30 min or faster.

  Cool mode mirrored (maximum − 0.1 °C; cool outside = below the minimum −
  1 °C, then cooling only above maximum + 1.5 °C).
- **Air temperature sensor (optional):** heat mode also starts when the air
  (10-min average) is below the minimum, cool mode when it is above the
  maximum — with the same waiting, gap and lockout as above. If the two
  sensors disagree (air cold, room near the maximum), the room sensor wins.
  A mode isn't left (idle exit or early switch) while the air is still
  outside the range, and the anti short cycle runs on the air too (see
  there). The target and setpoint still follow the room sensor, learning is
  paused while the air is outside the range, and the hard limit is the room
  sensor's only. The status shows the air in the `air` and
  `air_outside_range` attributes.
- **Presence (optional, with the air sensor):** while nobody is home the air
  sensor is ignored — it neither starts nor holds a mode, nor counts for the
  anti short cycle — and the control runs on the room sensor alone, as
  without an air sensor. Away is `not_home` or another zone (person, device
  tracker), `off` (occupancy sensor, input boolean) or an empty zone (state
  0); unknown or unavailable counts as home. A change takes effect at once.
  The status shows it in the `present` and `air_in_use` attributes (`air`
  still shows the measured air).
- **Heat → neutral** when the AC has idled for 60 min (power sensor or
  compressor), the room is at the target and the mode has lasted 2 h (and
  the air sensor, if set, is back at least at the minimum).
- **Early switch to neutral:** if it stays really warm outside (above the
  maximum + 2 °C for the next 2 h, or sun ≥ 400 W/m²) and the room is at
  least at the minimum. The room may then drift 0.3 °C below the minimum for
  up to 60 min before heat mode comes back. Cooling mirrored. The status names
  the cause (sunny / warm outside); the forecast of this 2-h window is in the
  status sensor's `exit_forecast_*` attributes (the forecast sensors show the
  1-h waiting window).
- **Protection:** at least 30 min between neutral and heat/cool, 6 h between
  heating and cooling; 1.5 °C beyond the range switches right away. If heat
  (cool) mode ended during a fan-only rest of the anti short cycle, the AC
  was in fan only already: going back to that mode needs no 30-min gap, only
  the rest's minimum time.
- **Your changes act at once:** for 10 min after you change the profile
  (temperatures, times, mode or preset, from anywhere), starting heat/cool
  skips the 30-min gap and the waiting for sun, warmth or cooler air, and a
  rest of the anti short cycle ends without its minimum time. Starts caused
  by the room or the day/night switch keep all of these.
- **Look ahead:** 30 min before a day/night switch (or the end of a manual
  override) the next period's range applies: pre-heat/-cool for it, skip
  what the old range no longer needs. Before the morning it pre-heats/-cools
  for the morning range; the end of the morning is not looked ahead to, so the
  morning keeps its full length.

**2. Setpoint and fan.** The fan runs *Fan while heating/cooling* (auto)
while the compressor runs and *compressor off* (silent) while it doesn't, so
the room air keeps moving. Whether it runs comes from the compressor sensor,
or else the power sensor (below 50 W = off). With a fan speed sensor it
waits until the fan has actually stopped (0); if the fan keeps running after
the compressor stops, the running fan mode stays. The compressor-off mode
then stays until the compressor runs again. The fan mode changes as soon as a
sensor shows a change. Heat mode holds minimum + 0.3 °C, cool mode maximum −
0.3 °C. The AC gets that target plus (heating) or minus (cooling) an
**offset** that makes up for its own sensor (it sits in its own air stream).
The offset is learned from the room sensor every 20 min: raised when the room
stays too cold while the AC idles or works gently, lowered when it's too warm
while the AC works. Nothing is learned during warm-up (high power), while the
AC cycles by itself, far from the target, or while the room is still changing
(current reading, 10-min and 30-min average must agree). Starting value
2 °C, range −2 to +6 °C, at most 0.5 °C per step.

**Also:** a change on the AC the control didn't send (remote, app, another
automation) pauses the control for 2 h; *End pause* or switching the control
off and on resumes it. The parts of a command (mode, setpoint, fan) are sent
one after another, each once the AC shows the previous one (at most 10 s), so
an AC that sends its whole state with every change doesn't undo them. The same
command is repeated at most every 10 min, once right away if the AC showed it
and then undid it by itself.
Room sensor unavailable: neutral. AC unavailable: nothing is sent. When the
AC (re)appears, e.g. because its integration starts after Home Assistant, and
after a (re)start of the control or of Home Assistant, the command is sent
again right away, and for 2 min the AC's changes aren't taken as manual
(integrations often report a default or restored state first). A command the AC's
integration doesn't finish within 30 s is given up and repeated later, so an
AC that isn't reachable yet can't block the control.

**Anti short cycle (switch).** For an AC that is too big for the room and
keeps switching its compressor on and off: while the switch is on, the
control itself runs the compressor in long runs with rests in between and
no longer lets the AC hold a setpoint (layer 1 stays the same).

| Phase | AC gets | Ends when |
| --- | --- | --- |
| Run | room + 5 °C (cooling: − 5 °C); within a run it only moves further | the room reaches the minimum + 0.8 °C (cooling: maximum − 0.8 °C), after at least 20 min; at once at the maximum |
| Rest | *Mode while neutral* (usually fan only) with the *compressor off* fan | the room is back at the minimum + 0.1 °C (cooling: maximum − 0.1 °C), after at least 15 min; at once at the hard limit |

Resting in fan only keeps the compressor off for sure: some ACs heat at any
setpoint in heat mode (e.g. a built-in heating compensation that makes
"17 °C" mean about 20 °C at their sensor). For the control it is still heat
(cool) mode. With *Rest with fan only* off, the AC stays in heat/cool mode
during a rest and gets 17 °C (cooling: 30 °C) instead, with the fan following
*compressor off*.

With an air temperature sensor, a rest also ends (after its minimum time)
when the air drops below the minimum (cooling: rises above the maximum), and
a run only ends once the air is back at the minimum + 0.7 °C (cooling:
maximum − 0.7 °C; the same band width as the room's 0.1 → 0.8 °C) too. So a
warm surface with cold air still heats.

The room (and air) is averaged over 5 min for this. Learning is paused while the switch
is on; leaving heat/cool mode (e.g. after 60 idle minutes in a long rest)
works as before. If the compressor still stops during a run, raise *Setpoint
while running*.

Every number above is a setting in the second step of *Configure*.

### Entities

For a profile called `Living room`:

| Entity | |
| --- | --- |
| `switch.living_room_climate_control` | control on/off (off: nothing is sent to the AC; room average, trend and forecast keep updating) |
| `switch.living_room_anti_short_cycle` | long runs and rests instead of the AC's own regulation (see above) |
| `button.living_room_end_pause` | end a pause after a manual change |
| `climate.living_room` | its current temperature is the room sensor |
| `sensor.living_room_control_status` | what it does, e.g. `Heating mode – holding 21.3 °C`; only changes when the situation changes, live values are attributes |
| `sensor.living_room_control_reason` | why the current heat/cool mode started; empty in neutral |
| `sensor.living_room_control_state` | `disabled`, `unavailable`, `paused`, `off`, `neutral`, `waiting`, `heating`, `cooling` |
| `number.living_room_heating_offset`, `number.living_room_cooling_offset` | learned offsets (can be set by hand) |
| diagnostic sensors (disabled by default) | room average, room trend, forecast outside minimum/maximum and radiation for the next waiting window, AC setpoint, waiting until, paused until |

## Upgrading

### From 0.15.x

New switch *Holiday mode* and setting *Holiday minimum* per profile (see
[Holiday mode](#holiday-mode)). It is off, so nothing changes by itself. Reload
the browser page for the card's new button.

### From 0.14.x

New *Morning* range and duration per profile (see [Morning](#morning)). It is
off until you set a duration, so nothing changes by itself. Reload the
browser page for the new card row.

### From 0.11.x

New buttons *Start day now* and *Start night now* on each profile's device.
Nothing to change.

### From 0.10.x

Heating (cooling) comes back without the 30-min gap after its mode ended
during a fan-only rest, and your own changes to the profile act at once
(see *Protection* and *Your changes act at once* above). Nothing to change.

### From 0.10.1

Fix: after a restart of Home Assistant the control could pause itself
("manual change on the AC") when the AC's integration switched from its
restored state to the real one. Nothing to change.

### From 0.10.0

Fix: if the AC's integration started after Home Assistant, the control could
stay stuck (or pause as if the AC was changed by hand) until the integration
was reloaded. Nothing to change.

### From 0.9.x

New settings *Fan after heating/cooling* and *…for* in *Configure* (AC modes
section). Off by default (0 min); nothing changes until you set a time.

### From 0.8.x

With *Anti short cycle* on, a rest now switches the AC to *Mode while
neutral* (usually fan only) instead of a low setpoint in heat/cool mode. For
the old behaviour turn off *Rest with fan only* in *Configure* (anti short
cycle section). Without anti short cycle nothing changes.

### From 0.7.3

New switch *Anti short cycle* (off by default) and its settings section in
*Configure*. Nothing changes until you turn it on.

### From 0.7.2

New setting *Fan while heating/cooling, compressor off* (default silent):
in heat and cool mode the fan now switches to it while the compressor is
off, and back to *Fan while heating/cooling* when it runs. Optionally add
an indoor fan speed sensor so it only switches once the fan has stopped.

### From 0.7.0

The forecast margins now count from the opposite limit of the range (warmth
from the maximum, cool air from the minimum). Options still at the old
defaults are converted automatically; check your own values under
*Configure*.

### From 0.6.x

The on/off control (heat to the middle of the range, then fan) is replaced
by the mode + setpoint control above. Presence is gone. Learned offsets are
kept. Open *Configure* once: choose the AC power sensor and check the new
settings (the old ones are dropped when you save).

### From 0.3.x

- Each period got a **maximum**; your existing temperatures become the
  minimum. New maximums default to 25 °C (day) and 24 °C (night), or 1 °C
  above the minimum if that's higher.
- The **Auto** mode is now the standard `heat_cool` mode and holds the range.
  A stored `auto` is converted automatically; automations that set
  `hvac_mode: auto` need to use `heat_cool`.
- `temperature` is now empty in heat_cool and off; use `target_temp_low` /
  `target_temp_high`, or `day_temp` / `night_temp`, which are always set.
- Existing entities keep their entity IDs (e.g.
  `number.living_room_day_temperature`); only their names change to
  *Day minimum* / *Night minimum*.

## Storage

Values are stored per entry in `.storage/heating_profile.<entry_id>`, the
state of the climate control in `.storage/heating_profile.<entry_id>.control`.
Both files are deleted when you remove the entry.

## Development

```bash
python3 -m venv .venv
.venv/bin/pip install -r requirements_test.txt
.venv/bin/pytest
```

## License

[MIT](LICENSE)
