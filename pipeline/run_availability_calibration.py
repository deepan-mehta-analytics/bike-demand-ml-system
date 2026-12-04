"""Weekly job: measure availability thresholds and drain rates, publish them to BigQuery.

Run with `python -m pipeline.run_availability_calibration [--dry-run]`.
`build_tables` is pure pandas (no I/O) and is what the tests exercise; `main`
does the BigQuery reading and writing. The BigQuery library is imported inside
the I/O helpers so the unit tests run without it installed.
"""
# ── Imports ───────────────────────────────────────────────────────────────
import argparse                                                # command-line flag parsing
from datetime import date, datetime, timezone                  # run date for the measured_on column

import pandas as pd                                            # all table building is pandas

from pipeline.availability_calibration import (                # Task 1 measurement functions, used unchanged
    CITY_TZ,                                                   # cities that can be measured
    add_outcome,                                               # adds emptied_next / change_next / local time
    busy_hours,                                                # busiest third of local hours
    days_of_data,                                              # well-covered local days
    drain_rates,                                               # per-station per-hour drain
    measure_thresholds,                                        # Few / Plenty thresholds
)

# ── Constants ─────────────────────────────────────────────────────────────
PROJECT = "bike-demand-ml-system"                              # GCP project that owns the dataset
DATASET = f"{PROJECT}.bike_demand"                             # dataset holding the snapshots and the output tables
SNAPSHOT_TABLE = f"{DATASET}.station_snapshots"                # 5-minute windows written by the poller
THRESHOLD_TABLE = f"{DATASET}.availability_thresholds"         # output: one row per city
DRAIN_TABLE = f"{DATASET}.station_drain_rates"                 # output: one row per station and local hour
ALL_CITIES = ["nyc", "dc", "london", "chicago", "paris", "seoul"]  # every city the app shows; unmeasured ones get rule rows
LOOKAHEAD_MIN = 30                                             # minutes ahead that "empties soon" looks
DAYS_READ = 7                                                  # how many days of snapshots the job reads
THRESHOLD_COLUMNS = [                                          # fixed column order of the thresholds table
    "city", "red_max", "green_min_normal", "green_min_busy", "lookahead_min",
    "source", "measured_on", "days_of_data", "observations",
]
SNAPSHOT_QUERY = f"""
SELECT city, station_id, window_start, avg_bikes_available, min_bikes_available
FROM `{SNAPSHOT_TABLE}`
WHERE window_start >= TIMESTAMP_SUB(CURRENT_TIMESTAMP(), INTERVAL {DAYS_READ} DAY)
"""                                                            # only the five needed columns, last 7 days


# ── Pure table building ───────────────────────────────────────────────────
def build_tables(snapshots: pd.DataFrame, today: date) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Turn raw 5-minute snapshot rows into the thresholds table and the drain-rates table."""
    threshold_rows = []                                        # one dict per city
    drain_parts = []                                           # drain-rate frames of measured cities
    for city in ALL_CITIES:                                    # every city gets a thresholds row
        city_rows = snapshots[snapshots["city"] == city]       # days_of_data and measure_thresholds expect one city
        days = 0                                               # covered days; stays 0 with no usable data
        measured = None                                        # becomes a dict when measurement succeeds
        outcome = None                                         # outcome frame, kept for drain rates
        if city in CITY_TZ and not city_rows.empty:            # paris and seoul have no zone entry, so never measured
            unique_rows = city_rows.drop_duplicates(subset=["city", "station_id", "window_start"])  # duplicates would look like gaps
            outcome = add_outcome(unique_rows)                 # next-30-minute outcomes per row
            days = days_of_data(outcome)                       # local days with enough windows
            measured = measure_thresholds(outcome, busy_hours(outcome))  # None when under 3 covered days
        if measured is not None:                               # enough data: store measured thresholds
            threshold_rows.append({                            # measured row
                "city": city,
                "red_max": measured["red_max"],
                "green_min_normal": measured["green_min_normal"],
                "green_min_busy": measured["green_min_busy"],
                "lookahead_min": LOOKAHEAD_MIN,
                "source": "measured",
                "measured_on": today,
                "days_of_data": days,
                "observations": measured["observations"],
            })
            drain_parts.append(drain_rates(outcome))           # per-station drain for this city
        else:                                                  # too little data: the app computes rule C live
            threshold_rows.append({                            # rule row with NULL thresholds
                "city": city,
                "red_max": None,
                "green_min_normal": None,
                "green_min_busy": None,
                "lookahead_min": LOOKAHEAD_MIN,
                "source": "rule",
                "measured_on": today,
                "days_of_data": days,
                "observations": 0,
            })
    thresholds = pd.DataFrame(threshold_rows, columns=THRESHOLD_COLUMNS)  # assemble the thresholds table
    for column in ["red_max", "green_min_normal", "green_min_busy", "lookahead_min", "days_of_data", "observations"]:  # integer columns
        thresholds[column] = thresholds[column].astype("Int64")  # nullable ints so rule rows can hold NULL
    drain_columns = ["city", "station_id", "local_hour", "net_change_per_30min", "observations"]  # fixed layout of the drain table
    drains = pd.concat(drain_parts, ignore_index=True) if drain_parts else pd.DataFrame(columns=drain_columns)  # empty frame when nothing measured
    drains = drains[drain_columns].astype({                    # fixed types, also when the frame is empty
        "city": "object", "station_id": "object", "local_hour": "Int64",
        "net_change_per_30min": "float64", "observations": "Int64",
    })
    return thresholds, drains                                  # both tables, no I/O done


# ── BigQuery I/O ──────────────────────────────────────────────────────────
def _write_table(client, frame: pd.DataFrame, table: str, schema: list) -> None:
    """Replace a BigQuery table with the frame, creating it if missing."""
    from google.cloud import bigquery                          # imported here so tests do not need the library
    job_config = bigquery.LoadJobConfig(                       # load-job settings
        schema=schema,                                         # explicit schema, no autodetect
        write_disposition=bigquery.WriteDisposition.WRITE_TRUNCATE,  # replace the whole table each week
        create_disposition=bigquery.CreateDisposition.CREATE_IF_NEEDED,  # create the table on first run
    )
    client.load_table_from_dataframe(frame, table, job_config=job_config).result()  # free batch load; wait for it to finish


def main(dry_run: bool) -> None:
    """Read 7 days of snapshots, build both tables, and write them (unless dry_run)."""
    from google.cloud import bigquery                          # imported here so tests do not need the library

    # ── Read ────────────────────────────────────────────────────
    client = bigquery.Client(project=PROJECT)                  # credentials come from the environment
    scan = client.query(SNAPSHOT_QUERY, job_config=bigquery.QueryJobConfig(dry_run=True, use_query_cache=False))  # estimate only, nothing runs
    print(f"Query would scan {scan.total_bytes_processed} bytes")  # bytes a real run would scan (a dry run bills nothing; real runs count against the free monthly terabyte)
    snapshots = client.query(SNAPSHOT_QUERY).to_dataframe()    # run the real read
    print(f"Read {len(snapshots)} snapshot rows")              # input size

    # ── Build ───────────────────────────────────────────────────
    thresholds, drains = build_tables(snapshots, datetime.now(timezone.utc).date())  # pure computation
    print(f"availability_thresholds: {len(thresholds)} rows ({(thresholds['source'] == 'measured').sum()} measured)")  # output size
    print(f"station_drain_rates: {len(drains)} rows")          # output size
    if dry_run:                                                # preview only
        print("Dry run: nothing written")                      # make the no-write explicit
        return                                                 # skip the writes

    # ── Write ───────────────────────────────────────────────────
    threshold_schema = [                                       # explicit thresholds schema
        bigquery.SchemaField("city", "STRING"),
        bigquery.SchemaField("red_max", "INTEGER"),
        bigquery.SchemaField("green_min_normal", "INTEGER"),
        bigquery.SchemaField("green_min_busy", "INTEGER"),
        bigquery.SchemaField("lookahead_min", "INTEGER"),
        bigquery.SchemaField("source", "STRING"),
        bigquery.SchemaField("measured_on", "DATE"),
        bigquery.SchemaField("days_of_data", "INTEGER"),
        bigquery.SchemaField("observations", "INTEGER"),
    ]
    drain_schema = [                                           # explicit drain-rates schema
        bigquery.SchemaField("city", "STRING"),
        bigquery.SchemaField("station_id", "STRING"),
        bigquery.SchemaField("local_hour", "INTEGER"),
        bigquery.SchemaField("net_change_per_30min", "FLOAT"),
        bigquery.SchemaField("observations", "INTEGER"),
    ]
    _write_table(client, thresholds, THRESHOLD_TABLE, threshold_schema)  # replace the thresholds table
    _write_table(client, drains, DRAIN_TABLE, drain_schema)    # replace the drain-rates table
    print("Both tables written")                               # success marker for the workflow log


if __name__ == "__main__":                                     # run as a script or `python -m`
    parser = argparse.ArgumentParser(description="Weekly availability calibration job")  # command-line interface
    parser.add_argument("--dry-run", action="store_true", help="read and compute, but write nothing")  # preview switch
    main(parser.parse_args().dry_run)                          # run the job
