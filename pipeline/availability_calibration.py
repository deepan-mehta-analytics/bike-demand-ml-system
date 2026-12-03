"""Measure per-city "Few / Plenty" bike thresholds and per-station drain rates.

Pure pandas functions with no BigQuery or other I/O. A weekly job reads the
5-minute `station_snapshots` windows, calls these functions, and publishes
the results for the Shiny app.

Method in one paragraph: for every station window we ask "did this station
hit zero bikes within the next 30 minutes?" (six following 5-minute windows,
all of which must exist). Grouping those answers by the number of bikes on
the dock now gives an empty-rate per bike count. "Plenty" (green) starts at
the smallest bike count whose empty-rate stays under 5 percent; "Few" (red)
covers the largest bike counts whose empty-rate is over 30 percent.
"""
# ── Imports ───────────────────────────────────────────────────────────────
import math                                                    # ceil for sizing the busy-hours group
import pandas as pd                                            # all data handling is pandas-only

# ── Constants ─────────────────────────────────────────────────────────────
CITY_TZ: dict[str, str] = {                                    # IANA time zone used for each city's local clock
    "nyc": "America/New_York",                                 # New York City
    "dc": "America/New_York",                                  # Washington DC shares the New York zone
    "london": "Europe/London",                                 # London
    "chicago": "America/Chicago",                              # Chicago
}
WINDOW_MINUTES = 5                                             # width of one station_snapshots window
WINDOWS_PER_DAY = 288                                          # 24 hours * 12 windows per hour
MIN_DAY_COVERAGE = 0.80                                        # a local day counts only with >= 80% of its windows
MIN_DAYS = 3                                                   # measured thresholds need at least this many covered days
EMPTY_RATE_GREEN = 0.05                                        # "Plenty" requires an empty-rate below 5%
EMPTY_RATE_RED = 0.30                                          # "Few" requires an empty-rate above 30%
MIN_OBS_PER_COUNT = 30                                         # a bike count with fewer observations is ignored as too sparse
RED_MAX_BOUNDS = (0, 4)                                        # allowed range for the highest "Few" bike count
GREEN_MIN_BOUNDS = (3, 15)                                     # allowed range for the lowest "Plenty" bike count


# ── Local time helper ─────────────────────────────────────────────────────
def _local_times(df: pd.DataFrame) -> pd.Series:
    """Return each row's wall-clock time in its city's zone (tz-naive), keyed like df."""
    parts = []                                                 # one converted series per city
    for city, rows in df.groupby("city"):                      # each city has its own zone
        utc_times = pd.to_datetime(rows["window_start"], utc=True)  # make sure the timestamps are UTC-aware
        local = utc_times.dt.tz_convert(CITY_TZ[city]).dt.tz_localize(None)  # shift to local wall-clock time, DST included
        parts.append(local)                                    # keep this city's result
    if not parts:                                              # empty input frame
        return pd.Series([], index=df.index, dtype="datetime64[ns]")  # nothing to convert
    return pd.concat(parts).reindex(df.index)                  # restore the original row order


# ── Outcome columns ───────────────────────────────────────────────────────
def add_outcome(df: pd.DataFrame, horizon: int = 6) -> pd.DataFrame:
    """Add bikes_now, emptied_next, change_next, complete, local_hour, local_date.

    Input columns: city, station_id, window_start (UTC), min_bikes_available,
    avg_bikes_available. Rows missing avg or min are dropped first.

    - bikes_now:    rounded average bikes in this window.
    - emptied_next: True if any of the next `horizon` windows had min bikes == 0.
    - change_next:  average bikes `horizon` windows later minus bikes_now
                    (NaN unless the row is complete).
    - complete:     all `horizon` following 5-minute windows exist. A gap is
                    never bridged, so rows just before a gap are incomplete.
    """
    # ── Prepare ─────────────────────────────────────────────────
    out = df.dropna(subset=["avg_bikes_available", "min_bikes_available"]).copy()  # unusable rows cannot be measured
    out["window_start"] = pd.to_datetime(out["window_start"], utc=True)  # normalise to UTC-aware timestamps
    out = out.sort_values(["city", "station_id", "window_start"]).reset_index(drop=True)  # time order within each station
    out["bikes_now"] = out["avg_bikes_available"].round().astype(int)  # whole bikes at this moment

    # ── Look ahead ──────────────────────────────────────────────
    by_station = out.groupby(["city", "station_id"], sort=False)  # shifts must not cross station boundaries
    step = pd.Timedelta(minutes=WINDOW_MINUTES)                # spacing between consecutive windows
    complete = pd.Series(True, index=out.index)                # starts true; any missing follower flips it
    emptied = pd.Series(False, index=out.index)               # starts false; any zero-min follower flips it
    for ahead in range(1, horizon + 1):                        # inspect each following window in turn
        later_start = by_station["window_start"].shift(-ahead)  # start time of the row `ahead` places later
        present = later_start == out["window_start"] + ahead * step  # true only if that row is exactly `ahead` windows later
        later_min = by_station["min_bikes_available"].shift(-ahead)  # minimum bikes in that later row
        complete = complete & present                          # every follower must be present
        emptied = emptied | (present & (later_min == 0))       # a present follower hit zero bikes
    later_avg = by_station["avg_bikes_available"].shift(-horizon)  # average bikes at +horizon
    out["emptied_next"] = emptied                              # outcome flag
    out["complete"] = complete                                 # full-horizon flag
    out["change_next"] = (later_avg - out["bikes_now"]).where(complete)  # bikes gained (+) or lost (-); NaN if incomplete

    # ── Local clock ─────────────────────────────────────────────
    local = _local_times(out)                                  # wall-clock time per row in its city's zone
    out["local_hour"] = local.dt.hour.astype(int)              # hour of day 0..23, DST-aware
    out["local_date"] = local.dt.date                          # calendar date in the city's zone
    return out                                                 # frame with all outcome columns


# ── Coverage guard ────────────────────────────────────────────────────────
def days_of_data(df: pd.DataFrame) -> int:
    """Count local calendar days with >= 80% of the 288 daily windows present.

    Expects one city's frame (columns city, window_start). Distinct window
    start times are counted across all stations, so one polled window counts
    once. DST days (276 or 300 windows) are judged against 288 for simplicity.
    """
    if df.empty:                                               # no rows means no days
        return 0                                               # nothing covered
    local = _local_times(df)                                   # local wall-clock time per row
    windows = pd.DataFrame({                                   # pair each local date with its window time
        "local_date": local.dt.date,                           # local calendar date
        "window_start": pd.to_datetime(df["window_start"], utc=True),  # UTC window start
    }).drop_duplicates()                                       # count each window once, however many stations reported
    per_day = windows.groupby("local_date").size()             # distinct windows present per local date
    return int((per_day >= MIN_DAY_COVERAGE * WINDOWS_PER_DAY).sum())  # days meeting the coverage bar


# ── Threshold helpers ─────────────────────────────────────────────────────
def clamp_thresholds(red_max: int, green_min_normal: int, green_min_busy: int) -> tuple[int, int, int]:
    """Clamp red_max to 0..4 and each green_min to 3..15, then force green_min > red_max."""
    red = min(max(int(red_max), RED_MAX_BOUNDS[0]), RED_MAX_BOUNDS[1])  # keep "Few" within its allowed range
    greens = []                                                # clamped green values
    for green in (green_min_normal, green_min_busy):           # treat normal and busy hours alike
        bounded = min(max(int(green), GREEN_MIN_BOUNDS[0]), GREEN_MIN_BOUNDS[1])  # keep "Plenty" within its allowed range
        greens.append(max(bounded, red + 1))                   # "Plenty" must start above where "Few" ends
    return red, greens[0], greens[1]                           # ordered, clamped result


def _empty_rates(rows: pd.DataFrame) -> pd.Series:
    """Empty-rate per bike count, keeping only counts with enough observations."""
    grouped = rows.groupby("bikes_now")["emptied_next"].agg(["mean", "size"])  # rate and sample size per bike count
    return grouped.loc[grouped["size"] >= MIN_OBS_PER_COUNT, "mean"].sort_index()  # drop sparse counts, ascending


def _green_min(rates: pd.Series) -> int | None:
    """Smallest bike count from which every well-sampled count stays under 5% empty-rate.

    Requiring all higher counts to stay under 5% (not just the count itself)
    stops one lucky low-sample count from lowering the line. If even the
    highest count fails, the upper clamp (15) is returned.
    """
    if rates.empty:                                            # nothing measurable in these rows
        return None                                            # caller falls back to the all-rows value
    green = GREEN_MIN_BOUNDS[1]                                # default when no count is safe enough
    for bikes, rate in reversed(list(rates.items())):          # walk from the most bikes downwards
        if rate < EMPTY_RATE_GREEN:                            # still safe at this count
            green = int(bikes)                                 # the line can move down to here
        else:                                                  # first unsafe count stops the walk
            break                                              # lower counts are not "Plenty"
    return green                                               # smallest bike count of the safe run


def _red_max(rates: pd.Series, green_min: int) -> int:
    """Largest well-sampled bike count below the green line with empty-rate over 30%; 0 if none."""
    risky = rates[(rates > EMPTY_RATE_RED) & (rates.index < green_min)]  # very likely to empty, and not already "Plenty"
    return int(risky.index.max()) if not risky.empty else 0    # highest risky count, or 0 when none


# ── Threshold measurement ─────────────────────────────────────────────────
def measure_thresholds(df: pd.DataFrame, busy_hours: set[int]) -> dict | None:
    """Measure red_max and green_min (normal and busy hours) for one city.

    `df` is one city's output of add_outcome. Only complete rows are used.
    Returns None when fewer than 3 local days are well covered.

    Handling of thin or jumpy data (kept deliberately simple):
    - bike counts with fewer than 30 observations are ignored;
    - green_min is the start of the unbroken run of safe counts that reaches
      the highest well-sampled count, so a single noisy low count cannot
      lower it;
    - red_max only looks at counts below green_min; 0 if none qualify;
    - if busy or normal rows alone have no well-sampled counts, the
      all-rows green_min is used for that group;
    - results are clamped by clamp_thresholds.
    """
    if days_of_data(df) < MIN_DAYS:                            # not enough covered days to trust
        return None                                            # caller keeps the previous or default thresholds
    rows = df[df["complete"]]                                  # only rows whose full 30-minute future is known
    overall_green = _green_min(_empty_rates(rows))             # all-hours green line, used as fallback
    is_busy = rows["local_hour"].isin(busy_hours)              # rows falling in busy local hours
    green_busy = _green_min(_empty_rates(rows[is_busy]))       # busy-hour green line
    green_normal = _green_min(_empty_rates(rows[~is_busy]))    # all other hours' green line
    fallback = overall_green if overall_green is not None else GREEN_MIN_BOUNDS[1]  # last resort when nothing is measurable
    green_busy = fallback if green_busy is None else green_busy  # fall back when busy rows are too thin
    green_normal = fallback if green_normal is None else green_normal  # fall back when normal rows are too thin
    red = _red_max(_empty_rates(rows), fallback) if overall_green is not None else 0  # "Few" measured on all hours
    red, green_normal, green_busy = clamp_thresholds(red, green_normal, green_busy)  # enforce bounds and ordering
    return {                                                   # result for the weekly job to store
        "red_max": red,                                        # highest bike count labelled "Few"
        "green_min_normal": green_normal,                      # lowest bike count labelled "Plenty" outside busy hours
        "green_min_busy": green_busy,                          # lowest bike count labelled "Plenty" in busy hours
        "observations": int(len(rows)),                        # complete rows behind the measurement
    }


# ── Busy hours ────────────────────────────────────────────────────────────
def busy_hours(df: pd.DataFrame) -> set[int]:
    """Return the third of local hours (8 of 24) where stations lose the most bikes.

    Choice: for each local hour, sum the negative `change_next` values over
    complete rows (total bikes taken in the following 30 minutes) and keep
    the 8 hours with the largest totals. Hours with no data count as zero;
    ties go to the earlier hour so the result is deterministic.
    """
    rows = df[df["complete"] & df["change_next"].notna()]      # rows with a known 30-minute change
    taken = (-rows["change_next"].clip(upper=0)).groupby(rows["local_hour"]).sum()  # bikes lost per local hour
    taken = taken.reindex(range(24), fill_value=0.0)           # every hour present, zero when unseen
    count = math.ceil(24 / 3)                                  # a third of the day is 8 hours
    ranked = sorted(range(24), key=lambda hour: (-taken[hour], hour))  # most bikes taken first, earlier hour breaks ties
    return set(ranked[:count])                                 # the busiest hours


# ── Drain rates ───────────────────────────────────────────────────────────
def drain_rates(df: pd.DataFrame, min_obs: int = 4) -> pd.DataFrame:
    """Average 30-minute net bike change per station and local hour.

    Negative means the station drains. Groups with fewer than `min_obs`
    complete observations are dropped. Output columns: city, station_id,
    local_hour, net_change_per_30min, observations.
    """
    rows = df[df["complete"] & df["change_next"].notna()]      # rows with a known 30-minute change
    grouped = rows.groupby(["city", "station_id", "local_hour"])["change_next"].agg(["mean", "size"])  # mean change and sample size
    grouped = grouped[grouped["size"] >= min_obs].reset_index()  # keep groups with enough observations
    grouped = grouped.rename(columns={"mean": "net_change_per_30min", "size": "observations"})  # plain-language names
    return grouped[["city", "station_id", "local_hour", "net_change_per_30min", "observations"]]  # fixed column order
