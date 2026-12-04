# Processed Data

Seoul-schema CSVs ready for `models/train.py`, plus two legacy files from the original R Shiny v1.0 pipeline. The six city files are generated outputs — do not edit them by hand.

---

## Files

### Active — multi-city training inputs

These six files share an identical 14-column Seoul schema and are passed directly to `models/train.py --city <name> --data <path>`.

| File | City | Rows | Source | How to regenerate |
|---|---|---|---|---|
| `seoul_bike_sharing.csv` | Seoul | 35,063 | `data/raw/seoul/seoul_joined.csv` (Jan 2022 – Dec 2025, refreshed in v4.5.0) | `python -m data.fetch_seoul_weather` |
| `london_bike_sharing.csv` | London | 17,414 | `data/raw/london/london_merged.csv` | `prepare_city_data.prepare_london()` |
| `nyc_bike_sharing.csv` | NYC | 34,187 | `data/raw/nyc/nyc_joined.csv` | `python -m data.fetch_nyc_weather` |
| `dc_bike_sharing.csv` | Washington DC | 37,663 | `data/raw/dc/dc_joined.csv` | `python data/fetch_dc_weather.py` |
| `paris_bike_sharing.csv` | Paris | 17,539 | `data/raw/paris/paris_joined.csv` | `python -m data.fetch_paris_weather` (2022 export dropped at fetch time as a data-quality gate — see `data/raw/README.md` Paris section for the Option B note) |
| `chicago_bike_sharing.csv` | Chicago | 32,720 | `data/raw/chicago/chicago_joined.csv` | `python -m data.fetch_chicago_weather` |

**Seoul schema** — 14 columns common to all six files:

```
DATE (DD/MM/YYYY), HOUR (0-23),
TEMPERATURE (°C), HUMIDITY (%), WIND_SPEED (m/s), VISIBILITY (10m units),
DEW_POINT_TEMPERATURE (°C), SOLAR_RADIATION (MJ/m²), RAINFALL (mm), SNOWFALL (cm),
SEASONS, HOLIDAY, FUNCTIONING_DAY,
RENTED_BIKE_COUNT  ← training target
```

---

### Legacy — R Shiny v1.0 pipeline (Seoul only)

These files were produced during the original R-based Seoul analysis and are retained for reference. They are **not consumed by the current Python ML system**.

| File | Shape | Description |
|---|---|---|
| `clean_bike_data.csv` | 8,465 × 18 | Seoul data after cleaning + one-hot encoding (lowercase columns, `season_spring/summer/autumn/winter` flags) — output of the original R pre-processing notebook |
| `model.csv` | 33 × 2 | IBM-provided linear-model coefficients (`Variable`, `Coef`) for the capstone Shiny app; the Shiny repo keeps its own copy and uses it when `USE_FASTAPI=false` or the API is unreachable |

---

## Notes

- City files are generated — do not edit them by hand; `model.csv` is supplied by IBM
- Regenerate by running the relevant fetch/prepare script (see table above)
- Training commands:
  ```
  python -m models.train --city seoul   --data data/processed/seoul_bike_sharing.csv
  python -m models.train --city london  --data data/processed/london_bike_sharing.csv
  python -m models.train --city nyc     --data data/processed/nyc_bike_sharing.csv
  python -m models.train --city dc      --data data/processed/dc_bike_sharing.csv
  python -m models.train --city paris   --data data/processed/paris_bike_sharing.csv
  python -m models.train --city chicago --data data/processed/chicago_bike_sharing.csv
  ```
- Tree count and size limits come from `forest_settings()` in `models/train.py` (v4.5.1), so these commands produce the same size-capped models the Docker image bakes in
- **Row order is not guaranteed.** Five files (all but London) are stored in `DD/MM/YYYY` text order, not time order. Training never relies on file order: `chronological_split()` in `models/features.py` sorts by `DATE` then `HOUR` before holding out the newest 20% (v4.5.2)
