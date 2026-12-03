"""Tests for pipeline.availability_calibration (pure pandas, no BigQuery)."""
# ── Imports ───────────────────────────────────────────────────────────────
from datetime import date                                    # run date passed to build_tables

import pandas as pd                                           # DataFrame construction for test fixtures

from pipeline.availability_calibration import (               # functions under test
    add_outcome,                                              # adds emptied_next / change_next / complete / local time
    busy_hours,                                               # picks the busiest third of local hours
    clamp_thresholds,                                         # clamps and orders red/green thresholds
    days_of_data,                                             # counts well-covered local calendar days
    drain_rates,                                              # per-station per-hour net change
    measure_thresholds,                                       # measures Few / Plenty thresholds for a city
)
from pipeline.run_availability_calibration import build_tables  # weekly job logic without I/O


# ── Helpers ───────────────────────────────────────────────────────────────

def make_frame(city, start, avg_values, min_values=None, station_id="s1"):
    """Build one station's 5-minute windows from lists of avg (and optional min) bikes."""
    count = len(avg_values)                                   # number of windows to create
    starts = pd.date_range(start, periods=count, freq="5min", tz="UTC")  # consecutive 5-minute UTC window starts
    return pd.DataFrame({                                     # assemble the BigQuery-shaped frame
        "city": city,                                         # city slug for every row
        "station_id": station_id,                             # station identifier for every row
        "window_start": starts,                               # UTC window start timestamps
        "avg_bikes_available": [float(v) for v in avg_values],  # average bikes per window
        "min_bikes_available": avg_values if min_values is None else min_values,  # minimum bikes per window
    })


def make_full_days(city, first_local_day, windows_per_day_list):
    """Build a city frame with the given number of windows on each consecutive local day."""
    parts = []                                                # one frame per local day
    for offset, windows in enumerate(windows_per_day_list):   # one entry per day
        local_midnight = pd.Timestamp(first_local_day, tz="America/New_York") + pd.Timedelta(days=offset)  # local day start
        start_utc = local_midnight.tz_convert("UTC")          # same instant expressed in UTC
        parts.append(make_frame(city, start_utc, [5] * windows))  # constant 5 bikes for the day's windows
    return pd.concat(parts, ignore_index=True)                # stack all days into one frame


# ── add_outcome ───────────────────────────────────────────────────────────

def test_add_outcome_flags_empty_within_30min():
    avg = [3] * 12                                            # station sits at 3 bikes for 12 windows
    mins_at_4 = [3] * 12                                      # minimum starts at 3 everywhere
    mins_at_4[4] = 0                                          # station empties in window +4 from the first row
    result = add_outcome(make_frame("nyc", "2026-01-10 12:00", avg, mins_at_4))  # compute outcomes
    assert bool(result.iloc[0]["emptied_next"]) is True       # empties inside the next 6 windows
    assert result.iloc[0]["bikes_now"] == 3                   # bikes_now is the rounded average
    mins_at_7 = [3] * 12                                      # second scenario: minimum starts at 3 again
    mins_at_7[7] = 0                                          # empties only in window +7, outside the horizon
    result_late = add_outcome(make_frame("nyc", "2026-01-10 12:00", avg, mins_at_7))  # compute outcomes
    assert bool(result_late.iloc[0]["emptied_next"]) is False  # +7 is beyond 30 minutes


def test_add_outcome_change_next_and_complete_at_end():
    avg = [5, 5, 5, 5, 5, 5, 2, 2]                            # drops from 5 to 2 bikes at window +6
    result = add_outcome(make_frame("nyc", "2026-01-10 12:00", avg))  # compute outcomes
    assert result.iloc[0]["change_next"] == -3                # average at +6 (2) minus bikes_now (5)
    assert bool(result.iloc[0]["complete"]) is True           # all 6 following windows are present
    assert bool(result.iloc[-1]["complete"]) is False         # the last row has no following windows


def test_incomplete_after_gap():
    frame = make_frame("nyc", "2026-01-10 12:00", [3] * 12)   # twelve consecutive windows
    frame = frame.drop(index=3).reset_index(drop=True)        # remove window 3 to create a polling gap
    result = add_outcome(frame)                               # compute outcomes
    assert bool(result.iloc[0]["complete"]) is False          # gap sits inside the next 6 windows
    after_gap = result[result["window_start"] == frame["window_start"].iloc[3]]  # row for window 4 (first after gap)
    assert bool(after_gap.iloc[0]["complete"]) is True        # windows after the gap are not bridged but are complete themselves


def test_local_hour_dst():
    spring = make_frame("nyc", "2026-03-08 07:00", [3])       # 07:00 UTC on US spring-forward day
    assert add_outcome(spring).iloc[0]["local_hour"] == 3     # clocks already moved to EDT (UTC-4)
    before = make_frame("nyc", "2026-03-07 07:00", [3])       # 07:00 UTC the day before
    assert add_outcome(before).iloc[0]["local_hour"] == 2     # still EST (UTC-5)


# ── days_of_data ──────────────────────────────────────────────────────────

def test_days_of_data_needs_80pct():
    frame = make_full_days("nyc", "2026-01-10", [288, 288, 202])  # two full days plus one at about 70 percent
    assert days_of_data(frame) == 2                           # the 70 percent day does not count


def test_days_of_data_empty_frame():
    frame = make_frame("nyc", "2026-01-10", [])               # zero rows
    assert days_of_data(frame) == 0                           # nothing to count


# ── measure_thresholds ────────────────────────────────────────────────────

def test_measure_none_under_3_days():
    frame = add_outcome(make_full_days("nyc", "2026-01-10", [288, 288]))  # only two covered days
    assert measure_thresholds(frame, busy_hours=set()) is None  # not enough data to measure


def make_synthetic_outcomes():
    """Three full days with a controlled empty-rate per bike count."""
    frame = make_full_days("nyc", "2026-01-10", [288, 288, 288])  # three covered local days
    frame["bikes_now"] = [i % 7 for i in range(len(frame))]   # bike counts 0..6 cycle evenly
    frame["complete"] = True                                  # treat every row as having a full horizon
    emptied = []                                              # collects the emptied_next flag per row
    seen = {}                                                 # running count of rows seen per bike count
    for bikes in frame["bikes_now"]:                          # walk rows in order
        position = seen.get(bikes, 0)                         # how many rows of this count came before
        seen[bikes] = position + 1                            # record this row
        if bikes <= 1:                                        # low counts empty half the time
            emptied.append(position % 2 == 0)                 # 50 percent empty rate
        elif bikes <= 4:                                      # middle counts empty one time in ten
            emptied.append(position % 10 == 0)                # 10 percent empty rate
        else:                                                 # high counts never empty
            emptied.append(False)                             # 0 percent empty rate
    frame["emptied_next"] = emptied                           # attach the controlled outcome
    frame["local_hour"] = (frame.index // 12) % 24            # spread rows across 24 local hours
    frame["change_next"] = -1.0                               # constant drain so busy_hours has data
    return frame                                              # ready for measure_thresholds


def test_measure_thresholds_synthetic():
    frame = make_synthetic_outcomes()                         # controlled empty rates
    result = measure_thresholds(frame, busy_hours={8, 9, 10, 11, 12, 13, 14, 15})  # any busy set with data
    assert result["red_max"] == 1                             # counts 0 and 1 empty 50 percent of the time
    assert result["green_min_normal"] == 5                    # counts 2..4 are 10 percent, 5 and up are 0
    assert result["green_min_busy"] == 5                      # same pattern holds on busy hours
    assert result["observations"] == len(frame)               # every complete row was used


def test_clamp_and_order():
    assert clamp_thresholds(9, 1, 20) == (4, 5, 15)           # red capped at 4, green_normal lifted above red, green_busy capped at 15
    assert clamp_thresholds(-2, 0, 2) == (0, 3, 3)            # red floored at 0, greens floored at 3
    assert clamp_thresholds(4, 3, 3) == (4, 5, 5)             # green must exceed red even after clamping


# ── busy_hours ────────────────────────────────────────────────────────────

def test_busy_hours_picks_top_third():
    frame = make_synthetic_outcomes()                         # constant drain across 24 hours
    frame.loc[frame["local_hour"] < 8, "change_next"] = -5.0  # hours 0..7 lose the most bikes
    assert busy_hours(frame) == set(range(8))                 # exactly the eight busiest hours


# ── drain_rates ───────────────────────────────────────────────────────────

def test_drain_rates_min_obs():
    rows = []                                                 # collects fixture rows
    for change in [-1.0, -2.0, -3.0, -4.0]:                   # four observations for station A at hour 8
        rows.append(("nyc", "A", 8, change))                  # one complete row
    for change in [-1.0, -2.0, -3.0]:                         # only three observations for station B at hour 8
        rows.append(("nyc", "B", 8, change))                  # one complete row
    frame = pd.DataFrame(rows, columns=["city", "station_id", "local_hour", "change_next"])  # build the frame
    frame["complete"] = True                                  # all rows have a full horizon
    result = drain_rates(frame)                               # default min_obs is 4
    assert list(result["station_id"]) == ["A"]                # station B dropped for too few observations
    assert result.iloc[0]["net_change_per_30min"] == -2.5     # mean of the four changes
    assert result.iloc[0]["observations"] == 4                # observation count reported
    assert list(result.columns) == ["city", "station_id", "local_hour", "net_change_per_30min", "observations"]  # exact output columns


# ── build_tables (end to end from raw snapshots) ──────────────────────────

def test_build_tables_rule_rows_for_unmeasured():
    sawtooth = [10 - (step % 11) for step in range(288 * 4)]  # bikes fall 10 -> 0 then jump back to 10, over 4 full days
    raw = make_frame("nyc", pd.Timestamp("2026-01-05", tz="America/New_York").tz_convert("UTC"), sawtooth)  # one station, 4 local days, nyc only
    raw = pd.concat([raw, raw.iloc[:50]], ignore_index=True)  # duplicate rows must not make windows look incomplete
    thresholds, drains = build_tables(raw, date(2026, 1, 9))  # run the whole pure job: add_outcome -> measure_thresholds -> tables
    assert list(thresholds["city"]) == ["nyc", "dc", "london", "chicago", "paris", "seoul"]  # all six cities, fixed order
    nyc = thresholds[thresholds["city"] == "nyc"].iloc[0]     # the measured row
    assert nyc["source"] == "measured"                        # four covered days is enough to measure
    assert nyc["days_of_data"] == 4                           # four fully covered local days
    assert nyc["observations"] > 1000                         # many complete rows behind the numbers
    assert nyc["measured_on"] == date(2026, 1, 9)             # stamped with the run date
    assert int(nyc["red_max"]) < int(nyc["green_min_normal"]) <= int(nyc["green_min_busy"])  # Few ends before Plenty starts
    assert 0 <= nyc["red_max"] <= 4                           # red clamp
    assert 3 <= nyc["green_min_normal"] <= 15 and 3 <= nyc["green_min_busy"] <= 15  # green clamp
    assert nyc["red_max"] == 4 and nyc["green_min_normal"] == 7  # sawtooth empties from counts 1-6 only, so 4 clamped and 7 safe
    rules = thresholds[thresholds["city"] != "nyc"]           # the five unmeasured cities
    assert (rules["source"] == "rule").all()                  # no data, so rule rows
    assert rules[["red_max", "green_min_normal", "green_min_busy"]].isna().all().all()  # thresholds are NULL for rule rows
    assert (rules["lookahead_min"] == 30).all()               # look-ahead is always 30 minutes
    assert (thresholds["lookahead_min"] == 30).all()          # also for the measured row
    assert set(drains["city"]) == {"nyc"}                     # drain rates only exist for the measured city
    assert len(drains) > 0                                    # and there are some
    assert list(drains.columns) == ["city", "station_id", "local_hour", "net_change_per_30min", "observations"]  # table layout
