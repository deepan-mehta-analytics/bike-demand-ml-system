# 🚴 Bike Demand ML System

## ⚡ Quick Summary

This project started as the **Python ML backend** for a companion R Shiny capstone dashboard — a FastAPI service wrapping a Seoul Random Forest model. It didn't stop there. Across sixteen releases (v1.0.0 → v4.6.1) it grew into a multi-city ML platform: managed retraining on Vertex AI, MLflow experiment tracking, a GCS-backed model registry with RMSE promotion gates, a live GBFS station data pipeline, and a CI-enforced accuracy test suite. The origin is still visible in the architecture; the engineering layers built on top are the portfolio signal.

**What it became — across sixteen releases**

- **Multi-city Random Forest inference API** — per-city RF models for all 6 cities (Seoul, London, NYC, Washington DC, Paris, Chicago) served via a Pydantic-validated `/predict` endpoint on GCP Cloud Run; lazy-loaded singleton service layer decouples business logic from the API surface; train/serve feature schema persisted via `joblib` to prevent skew. Since v4.5.1 the six models are size-capped per city and stored compressed (38 MB together on disk, from ~1.2 GB) so they all fit in one 512 MiB instance, with equal or better RMSE in 4 of 6 cities, and a CI gate fails any model that grows back.
- **Vertex AI managed retraining** — a `bike-demand-trigger` Cloud Run service submitted a 6-combo hyperparameter sweep to Vertex AI every Sunday; results tracked in SQLite + GCS-backed MLflow; a 3% RMSE gate enforced model quality before any city model was promoted to the Production registry. *(Deactivated June 2026 — portfolio mode; static models are sufficient for demos. Re-enable by redeploying `bike-demand-trigger` and restoring the Cloud Scheduler cron.)*
- **Per-city data pipelines** — Open-Meteo historical API + GBFS open data fetchers for each city; Seoul rebuilt to a 4-year OA-15182 hourly scope (v4.2.0 → refreshed 2026-06-02, 35,063 rows, RMSE 1,635.16 on a true time-ordered hold-out); Paris re-aligned to wall-clock-local time with a 2022 anomaly data-quality drop (v4.3.0). GBFS live station feed live again since 2026-11-27 (paused June–November for zero cost) with hard runaway limits and daily cost-audit alerts.
- **Weekly availability calibration** — a Monday GitHub Actions job (`availability-calibration.yml`) measures, per city, the bike count below which a station is likely to empty within 30 minutes, plus per-station hourly drain rates, from the last 7 days of `station_snapshots`; it publishes two small BigQuery tables that drive the Shiny dashboard's Few bikes / Some / Plenty station filter and its Operator outlook (Empty soon / Balanced / Full soon in 30 minutes). Verified on BigQuery 2026-12-03: 10.8 M snapshot rows read, 4 cities measured, 150,770 station-hour drain rates written *(v4.6.0)*. The scheduled runs on 7 and 14 December each read about 12.65 M rows and measured the same 4 cities.
- **CI-enforced accuracy gates** — 132-test pytest suite (64 ML inference + data + availability calibration, 63 cost-audit, 5 billing kill-switch): schema guards, a time-ordered split guard, per-city RMSE + model-size gates, no-fallback routing guarantees, Dataflow pipeline contracts, GBFS 5-min window aggregator unit tests, and GCP resource health checks; enforced on every push via GitHub Actions.

**Engineering choices that signal the skills**

Four decisions in the version history show judgment beyond "make it work":

*GCP pipeline right-sizing (v3.1.0):* The live station data pipeline shipped first as **Apache Beam / Dataflow** — managed streaming, Pub/Sub ingestion, windowed aggregations. After running it in production, it was rebuilt:

- **Why Dataflow was wrong** — designed for large-scale continuous streams; polling four GBFS feeds (NYC, DC, London, Chicago) every five minutes is a cron job, not a streaming problem. Dataflow was burning paid GCP resources on a workload that never needed its machinery.
- **What replaced it** — a **Cloud Run** service triggered by **Cloud Scheduler** (5-min cron, OIDC auth), writing station snapshots to a BigQuery 7-day partitioned table via load jobs — unconditionally free at this volume.
- **Outcome** — the same live data in the Shiny GCP Stream tab; zero always-free-tier cost; no Beam pipeline, no job monitoring.

*Data quality discipline (v4.3.0):* Paris 2022 training data was dropped as a data-quality gate: its rush-hour peaks came two hours later than 2023 and 2024 in every month; root cause not identified. Together with the same release's time-zone fix, RMSE improved from 23.30 → 20.51 (both measured on the pre-v4.5.2 split). Knowing when to *exclude* data — and being able to justify it against the metric — is a model engineering judgment the RMSE tables in this repo make explicit.

*Honest evaluation (v4.5.2):* An audit of the "chronological 80/20 split" found that five of the six city CSVs were stored in `DD/MM/YYYY` text order and never re-sorted, so the test set was days 25–31 of every month rather than the newest period. Sorting by time before the split raised the reported RMSE by 3–41% (London unchanged); those higher numbers are the honest ones and are the ones published. A follow-up experiment tested six ways of handling demand trends across all cities before choosing a direction (see [How this system handles changing trends](#how-this-system-handles-changing-trends)).

*Training on what serving can supply (v4.6.1):* The dashboard's weather forecast has no dew point, solar radiation or snowfall, so it always sent 0 for them, while the models had trained on real values. Replaying the hold-out with those zeros showed what the published score hid: Seoul's RMSE rose 5.3% (1,637.84 → 1,724.18) and its predictions fell by about 274 bikes/hr. Retraining without the three fields changed no city's RMSE by more than 0.4%, so they were removed, and tests keep them out.

*Service-layer architecture:* Business logic lives in `services/predictor.py`, not in `api/app.py`. The API surface calls the service; the service calls the inference pipeline. This decoupling means logging, monitoring, A/B testing, or model versioning can be wired in without touching the API contract — a standard production ML engineering pattern that notebook-to-API migrations routinely skip.

### Capstone companion backend. Evolved into a production ML platform. The engineering layers are the portfolio.

---

## 🏷️ Project Badges

[![CI](https://github.com/deepan-mehta-analytics/bike-demand-ml-system/actions/workflows/ci.yml/badge.svg)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system/actions/workflows/ci.yml)
[![Python](https://img.shields.io/badge/Python-3.11-blue?style=for-the-badge&logo=python&logoColor=white)](https://www.python.org/)
[![scikit-learn](https://img.shields.io/badge/scikit--learn-1.8-F7931E?style=for-the-badge&logo=scikit-learn&logoColor=white)](https://scikit-learn.org/)
[![FastAPI](https://img.shields.io/badge/FastAPI-Inference_API-009688?style=for-the-badge&logo=fastapi&logoColor=white)](https://fastapi.tiangolo.com/)
[![pandas](https://img.shields.io/badge/pandas-3.x-150458?style=for-the-badge&logo=pandas&logoColor=white)](https://pandas.pydata.org/)
[![Pydantic](https://img.shields.io/badge/Pydantic-Validation-E92063?style=for-the-badge&logo=pydantic&logoColor=white)](https://docs.pydantic.dev/)
[![Docker](https://img.shields.io/badge/Docker-Containerised-2496ED?style=for-the-badge&logo=docker&logoColor=white)](https://www.docker.com/)
[![Status](https://img.shields.io/badge/v3.0.0-Released-success?style=for-the-badge)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system)
[![Status](https://img.shields.io/badge/v3.1.0-Released-success?style=for-the-badge)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system/releases/tag/v3.1.0)
[![Status](https://img.shields.io/badge/v4.0.0-Released-success?style=for-the-badge)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system)
[![Status](https://img.shields.io/badge/v4.1.0-Released-success?style=for-the-badge)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system)
[![Status](https://img.shields.io/badge/v4.2.0-Released-success?style=for-the-badge)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system/releases/tag/v4.2.0)
[![Status](https://img.shields.io/badge/v4.3.0-Released-success?style=for-the-badge)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system/releases/tag/v4.3.0)
[![Status](https://img.shields.io/badge/v4.4.0-Released-success?style=for-the-badge)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system/releases/tag/v4.4.0)
[![Status](https://img.shields.io/badge/v4.5.0-Released-success?style=for-the-badge)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system/releases/tag/v4.5.0)
[![Status](https://img.shields.io/badge/v4.5.1-Released-success?style=for-the-badge)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system/releases/tag/v4.5.1)
[![Status](https://img.shields.io/badge/v4.5.2-Released-success?style=for-the-badge)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system/releases/tag/v4.5.2)
[![Status](https://img.shields.io/badge/v4.6.0-Released-success?style=for-the-badge)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system/releases/tag/v4.6.0)
[![Status](https://img.shields.io/badge/v4.6.1-Released-success?style=for-the-badge)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system/releases/tag/v4.6.1)
[![Cloud Run](https://img.shields.io/badge/Cloud_Run-Live-4285F4?style=for-the-badge&logo=googlecloud&logoColor=white)](https://bike-demand-api-76372oragq-uc.a.run.app)
[![GBFS Poller](https://img.shields.io/badge/GBFS_Poller-Live-brightgreen?style=for-the-badge&logo=googlecloud&logoColor=white)](https://github.com/deepan-mehta-analytics/bike-demand-ml-system)
[![Prometheus](https://img.shields.io/badge/Prometheus-metrics-orange?style=for-the-badge&logo=prometheus&logoColor=white)](https://bike-demand-api-76372oragq-uc.a.run.app/metrics)

---

## 📌 Project Overview
This project implements an **end-to-end machine learning system** for forecasting hourly bike-rental demand. It evolves from data analytics into a structured ML platform with a clean separation between training, persistence, business logic, and API delivery.

It trains across **six cities** (Seoul, London, NYC, Washington DC, Paris, Chicago) on a shared 14-column schema, demonstrating ML engineering patterns required to ship a model from notebook into a deployable multi-city API.

It implements:

- **Train / Inference separation** — independent pipelines that share a single feature engineering module to guarantee schema consistency
- **Model persistence** — trained model and feature schema serialised via `joblib` for reproducible deployment
- **Service-layer architecture** — business logic decoupled from the API surface, enabling future extensions (logging, monitoring, A/B testing) without touching API code
- **FastAPI inference API** — Pydantic-validated `/predict` endpoint with batch support and auto-generated Swagger UI
- **Lazy artifact loading** — singleton pattern that loads the model once per process and gracefully tolerates missing artifacts at import time
- **Reproducible feature schema** — feature columns persisted at training time and re-aligned at inference; models train only on inputs the live forecast can supply, which prevents train/serve skew (v4.6.1)
- **Tree-aware pipeline** — no scaling overhead since Random Forest is invariant to monotonic feature transforms

---

## ⚙️ Tech Stack

| Layer | Tool | Purpose |
|---|---|---|
| Language | Python 3.11+ | Implementation language |
| ML Framework | scikit-learn | Random Forest training, evaluation, feature pipelines |
| Data Processing | pandas + NumPy | DataFrame operations, datetime feature engineering |
| Model Persistence | joblib | Serialise model + feature schema to disk |
| API Framework | FastAPI | Inference endpoint with auto-generated OpenAPI documentation |
| Validation | Pydantic v2 | Strict request schema validation at the API boundary |
| ASGI Server | uvicorn | Production-grade ASGI server for FastAPI |
| Containerisation | Docker + Docker Compose | python:3.11-slim image; all 6 city models baked into image at build time |
| Testing | pytest + httpx + anyio | Schema guard, RMSE + model-size gates (6 cities), routing guarantee, async API tests |
| Linting / CI | ruff + GitHub Actions | Lint → test → docker build → RMSE accuracy gates (Job 6) on push to main; runners pinned to `ubuntu-26.04` (moved from 24.04 after a green trial run, 2026-11-27) and a guard job fails on any `*-latest` label |
| Experiment Tracking | MLflow *(v4.0.0)* | GCS-backed run tracking, model registry, RMSE gate *(paused since June 2026)* |
| ML Platform | Vertex AI *(v4.0.0)* | Managed CustomJob for the weekly hyperparameter sweep *(paused since June 2026; zero-cost hold)* |
| Serving | GCP Cloud Run | `bike-demand-api` (512 MiB), `gbfs-poller`, `cost-audit`, `billing-kill-switch` |
| Data Warehouse | BigQuery | `station_snapshots` live station table (free load jobs), `availability_thresholds` + `station_drain_rates` (weekly calibration, v4.6.0) and the billing export for cost checks |
| Scheduling | Cloud Scheduler · GitHub Actions | GBFS poller every 5 min; cost audit daily 09:00 UTC (OIDC); availability calibration Mondays 03:00 UTC (GitHub Actions) |
| Alerting | Slack webhook (Secret Manager) + Cloud Monitoring | Daily cost-audit alerts in a private Slack channel and a log-based email alert policy |
| Streaming (legacy) | Pub/Sub + Apache Beam on Dataflow *(v3.0.0)* | Original live-station path, superseded by the Cloud Run poller in v3.1.0; code kept runnable |

---

## 🎯 Business Problem

Public bike-share operators need to forecast hourly demand in order to balance fleet positioning, station rebalancing, and maintenance windows against highly variable weather and temporal effects. Under-supply costs revenue and rider trust; over-supply costs operations and capital.

> **How do we deliver an automated, reproducible ML system that converts weather and temporal signals into reliable hourly demand forecasts, served through a production-grade inference API ready for downstream consumption?**

---

## 🏗️ System Architecture

```
[Raw CSV]  ──►  [Feature Engineering]  ──►  [Time-ordered Train / Test Split]
     ──►  [Random Forest Training]  ──►  [Persist Model + Feature Schema]
                                                     │
                                                     ▼
[Client]  ──►  [FastAPI /predict]  ──►  [Service Layer]  ──►  [Inference Pipeline]  ──►  [Predictions]
```

| Component | Module | Responsibility |
|---|---|---|
| 📊 Features | `models/features.py` | Datetime parsing, temporal feature extraction, one-hot encoding, `chronological_split` (sort by time, hold out the newest 20%) |
| 🎓 Training | `models/train.py` | Train RF, evaluate (RMSE), persist artifacts, report feature importances |
| 🔮 Inference | `models/predict.py` | Load artifacts, transform input, align schema, generate predictions |
| 🧠 Service | `services/predictor.py` | Lazy-loaded singleton wrapping the inference pipeline |
| 🌐 API | `api/app.py` | FastAPI app: `/`, `/predict`, `/docs` with Pydantic schemas |

---

## 📁 Repository Structure

```
bike-demand-ml-system/
│
├── README.md
├── requirements.txt                    ← pinned Python dependencies (inference API + tests)
├── requirements-pipeline.txt           ← Dataflow pipeline-only deps (apache-beam, pubsub, pyyaml) — not in Docker image
├── requirements-poller.txt             ← v3.1.0 GBFS poller deps (fastapi, uvicorn, google-cloud-bigquery, httpx)
├── requirements-vertex.txt             ← training container deps (google-cloud-aiplatform, mlflow, pandas<3)
├── Dockerfile                          ← inference API image: python:3.11-slim, non-root user, health check
├── Dockerfile.training                 ← training + trigger container; bakes 4 city CSVs (Seoul, London, NYC, DC); CMD runs retrain_job.py; not built by CI since 2026-06-01 (retraining paused)
├── Dockerfile.poller                   ← v3.1.0 slim image for `gbfs-poller` Cloud Run service (FastAPI + BigQuery client)
├── docker-compose.yml                  ← local dev orchestration; models baked into image
├── .dockerignore                       ← keeps venv/, .git/, caches, .env, models/*.pkl, mlruns/ and data/raw/ out of the build context
├── .gitignore
├── LICENSE                             ← All Rights Reserved (MIT up to v4.5.1)
├── pytest.ini                          ← pytest settings: import path and the `slow` marker
│
├── .github/
│   └── workflows/
│       ├── availability-calibration.yml ← Mondays 03:00 UTC + manual: weekly availability calibration job (ubuntu-26.04)
│       └── ci.yml                      ← lint → pytest → docker build → GHCR + GAR push → Cloud Run deploy; RMSE gates; runner pin guard (all on ubuntu-26.04)
│
├── data/
│   ├── prepare_city_data.py            ← normalise city CSVs to Seoul schema
│   ├── fetch_seoul_weather.py          ← OA-15182 monthly per-trip CSVs → hourly counts + Open-Meteo join for Seoul
│   ├── fetch_nyc_weather.py            ← Open-Meteo historical fetch + join for NYC
│   ├── fetch_dc_weather.py             ← Capital Bikeshare trip aggregation + Open-Meteo join for DC
│   ├── fetch_paris_weather.py          ← Vélib' Métropole counter ZIPs + Open-Meteo join for Paris
│   ├── fetch_chicago_weather.py        ← Divvy quarterly CSVs + Open-Meteo join for Chicago
│   ├── raw/
│   │   ├── seoul/                          ← OA-15182 monthly per-trip CSVs (2022-2025, gitignored) + Open-Meteo weather + joined CSV
│   │   ├── london/london_merged.csv        ← Kaggle London dataset
│   │   ├── nyc/                            ← BigQuery export + Open-Meteo weather + joined CSV
│   │   ├── dc/                             ← Capital Bikeshare CSVs + Open-Meteo weather + joined CSV
│   │   │   └── trips/                      ← raw quarterly/annual Capital Bikeshare CSVs
│   │   ├── paris/                          ← Vélib' annual ZIPs (2023–2024; 2022 dropped) + Open-Meteo weather
│   │   └── chicago/                        ← Divvy quarterly CSVs (2019–2022) + Open-Meteo weather
│   └── processed/                      ← Seoul-schema CSVs ready for models/train.py
│
├── models/
│   ├── features.py                     ← shared feature pipeline (used by train + predict) + chronological_split (used by train, retrain and the accuracy gates)
│   ├── train.py                        ← training CLI: --city, --data; per-city forest_settings(); saves to artifacts/<city>/
│   ├── predict.py                      ← inference pipeline: load_artifacts(city), predict()
│   ├── export_feature_importance.py    ← writes reports/feature_importance.csv (per-city factor weights) for the Shiny "What drives demand" chart
│   ├── __init__.py
│   └── artifacts/                      ← per-city artifact directories (gitignored)
│       ├── seoul/                      ← random_forest_model.pkl + feature_columns.pkl
│       ├── london/                     ← random_forest_model.pkl + feature_columns.pkl
│       ├── nyc/                        ← random_forest_model.pkl + feature_columns.pkl
│       ├── dc/                         ← random_forest_model.pkl + feature_columns.pkl
│       ├── paris/                      ← random_forest_model.pkl + feature_columns.pkl
│       └── chicago/                    ← random_forest_model.pkl + feature_columns.pkl
│
├── reports/
│   └── feature_importance.csv          ← per-city feature importances of the v4.5.2 models (one-hot columns summed), consumed by the Shiny dashboard
│
├── services/
│   └── predictor.py                    ← service layer: lazy singleton, decouples API from ML
│
├── api/
│   └── app.py                          ← FastAPI app: /, /predict, /docs
│
├── tests/
│   ├── conftest.py                     ← anyio asyncio backend fixture for async tests
│   ├── test_features.py                ← unit tests: temporal extraction, one-hot, frozen schema guard, time-ordered split
│   ├── test_api.py                     ← integration tests: 200/422 via httpx.AsyncClient
│   ├── test_model_accuracy.py          ← RMSE + model-size gates: per-city accuracy and size assertions (slow, CI Job 6)
│   ├── test_fetch_seoul.py             ← Seoul source fetch: annual/monthly CSV globbing + re-run guard against double counting
│   ├── test_routing.py                 ← routing tests: no-fallback guarantee for Paris/Chicago/NYC/DC
│   ├── test_export_feature_importance.py ← one-hot folding + ordering for the feature-importance export
│   ├── test_pipeline.py                ← Dataflow pipeline tests: DoFn unit + DirectRunner end-to-end (needs requirements-pipeline.txt)
│   ├── test_window_agg.py              ← v3.1.0 poller: 5-min window aggregator unit tests (avg/min/max, multi-city, rounding)
│   ├── test_gbfs_poller_service.py     ← v3.1.0 poller: FastAPI service contract tests
│   ├── test_availability_calibration.py ← availability calibration: outcome flags, coverage guard, thresholds, drain rates, end-to-end build_tables
│   ├── test_cost_audit.py              ← cost-audit: thresholds, plain-English alert wording, mocked checks, handler
│   └── test_billing_kill_switch.py     ← billing kill switch: below-budget no-op, per-project errors, dry run, malformed message (fake billing client)
│
├── cost-audit/                         ← v4.4.0 daily read-only cost audit (private Cloud Run service, Scheduler 09:00 UTC)
│   ├── main.py                         ← HTTP handler: run checks → evaluate → Slack post + one JSON log line for the email alert
│   ├── checks.py                       ← 9 read-only resource readers (registry, VMs, Vertex, BigQuery, spend, GCS, Cloud Run, memory errors, GBFS poller)
│   ├── thresholds.py                   ← pure threshold evaluation, no GCP calls
│   ├── notify.py                       ← plain-English wording + urgency tags; Slack message and markdown email summary
│   ├── email_alert_template.md         ← documentation text of the Cloud Monitoring email alert policy
│   ├── Dockerfile                      ← functions-framework image
│   └── requirements.txt                ← cost-audit-only dependencies
│
├── billing-kill-switch/                ← private Cloud Run service: unlinks project billing when the monthly budget reaches 100%
│   ├── main.py                         ← budget message handler: acts only at or above the budget, one project at a time, `DRY_RUN` support
│   └── requirements.txt                ← kill-switch-only dependencies
│
├── config/
│   └── gcp_config.yaml                 ← GCP project, Pub/Sub topic, BigQuery, Dataflow, GBFS city URLs
│
├── pipeline/
│   ├── __init__.py                     ← marks pipeline/ as a Python package
│   ├── gbfs_to_pubsub.py               ← legacy: GBFS station poller → Pub/Sub topic (v3.0.0 Dataflow path; superseded by gbfs_poller_service.py in v3.1.0)
│   ├── dataflow_job.py                 ← legacy: Apache Beam Pub/Sub → 5-min FixedWindows → BigQuery (retained intact)
│   ├── gbfs_poller_service.py          ← v3.1.0 Cloud Run service: poll GBFS feeds → 5-min window agg → BigQuery free batch load (zero-cost replacement for Dataflow path)
│   ├── window_agg.py                   ← v3.1.0 pure-Python helper: group GBFS snapshots by (city, station) → avg/min/max bike counts per window
│   ├── availability_calibration.py     ← pure-pandas measurement: 30-minute empty outcomes, covered-day guard, Few / Plenty thresholds, busy hours, drain rates
│   ├── run_availability_calibration.py ← weekly job: reads 7 days of station_snapshots, build_tables, replaces availability_thresholds + station_drain_rates (`--dry-run` writes nothing)
│   ├── retrain_job.py                  ← Vertex AI entry point: 6-combo sweep → MLflow → RMSE gate → Model Registry
│   └── vertex_trigger.py               ← Cloud Run HTTP handler: POST /trigger → submit CustomJob async
│
└── venv/                               ← virtual environment (gitignored)
```

---

## ▶️ How to Run

### 📌 Option 1 — Local (Recommended for development)

> All six city processed datasets are committed to the repo — no data download is needed. Clone, install, train, run.

#### 1. Clone the repository

```bash
git clone https://github.com/deepan-mehta-analytics/bike-demand-ml-system.git
cd bike-demand-ml-system
```

#### 2. Create and activate a virtual environment

```bash
# Windows
python -m venv venv
venv\Scripts\activate

# macOS / Linux
python -m venv venv
source venv/bin/activate
```

#### 3. Install dependencies

```bash
pip install -r requirements.txt
```

#### 4. Train a city model

All six city CSVs are in `data/processed/` — no download required. Train one or all:

```bash
# Train Seoul (default; uses data/processed/seoul_bike_sharing.csv)
python -m models.train

# Train a specific city
python -m models.train --city paris --data data/processed/paris_bike_sharing.csv
python -m models.train --city london --data data/processed/london_bike_sharing.csv
python -m models.train --city nyc    --data data/processed/nyc_bike_sharing.csv
python -m models.train --city dc     --data data/processed/dc_bike_sharing.csv
python -m models.train --city chicago --data data/processed/chicago_bike_sharing.csv
```

Each command produces `models/artifacts/<city>/random_forest_model.pkl` and `feature_columns.pkl`, and prints RMSE plus top-10 feature importances to stdout.

#### 5. Start the inference API

```bash
uvicorn api.app:app --reload
```

The API is now live at `http://127.0.0.1:8000`. Open `http://127.0.0.1:8000/docs` for the interactive Swagger UI.

#### 6. Send a prediction request

```bash
curl -X POST http://127.0.0.1:8000/predict \
  -H "Content-Type: application/json" \
  -d '{
    "city": "Seoul",
    "data": [{
      "DATE": "01/12/2024", "HOUR": 8,
      "TEMPERATURE": -5.2, "HUMIDITY": 37,
      "WIND_SPEED": 2.2, "VISIBILITY": 2000,
      "DEW_POINT_TEMPERATURE": -17.6, "SOLAR_RADIATION": 0.0,
      "RAINFALL": 0.0, "SNOWFALL": 0.0,
      "SEASONS": "Winter", "HOLIDAY": "No Holiday",
      "FUNCTIONING_DAY": "Yes"
    }]
  }'
```

Expected response: `{"predictions": [1570.08]}`

> **`city`** is optional — defaults to `"Seoul"` if omitted. Pass `"city": "London"`, `"city": "nyc"`, `"city": "Paris"`, `"city": "Chicago"`, or `"city": "Washington DC"` to route to per-city artifacts. Unknown cities fall back to Seoul.

#### Optional — Regenerate the Seoul processed CSV from source

The committed `data/processed/seoul_bike_sharing.csv` (35,063 rows, Jan 2022 – Dec 2025) is derived from Seoul OpenData [OA-15182](https://data.seoul.go.kr/dataList/OA-15182/F/1/datasetView.do). It is already in git — no regeneration is needed unless you want to incorporate newer annual data. If you do:

```bash
# Download annual ZIPs from data.seoul.go.kr into data/raw/seoul/,
# rename monthly CSVs to YYYY-MM.csv, then aggregate + join weather:
python -m data.fetch_seoul_weather
# Retrain with the refreshed processed file:
python -m models.train --city seoul --data data/processed/seoul_bike_sharing.csv
```

---

### 🐳 Option 2 — Docker Compose

Model artifacts are baked into the image at build time — no local training step required.

```bash
# Build the image (trains all 6 city models during build) and start the container
docker compose up --build

# API is live at http://localhost:8000
```

---

### 📦 Option 3 — Pull from GitHub Container Registry

Pre-built image with all 6 city models baked in. Published automatically on every merge to `main` via GitHub Actions — no manual build required.

```bash
docker pull ghcr.io/deepan-mehta-analytics/bike-demand-ml-system:latest
docker run -p 8000:8000 ghcr.io/deepan-mehta-analytics/bike-demand-ml-system:latest
```

API is live at `http://localhost:8000`. Open `http://localhost:8000/docs` for the Swagger UI.

---

### ☁️ Option 4 — Cloud Run (GCP)

Deploy the GHCR image to Google Cloud Run. Requires the `gcloud` CLI authenticated to a GCP project with Cloud Run enabled.

```bash
gcloud run deploy bike-demand-api \
  --image ghcr.io/deepan-mehta-analytics/bike-demand-ml-system:latest \
  --platform managed \
  --region us-central1 \
  --allow-unauthenticated \
  --memory 512Mi \
  --concurrency 80 \
  --port 8000
```

Cloud Run returns a service URL on first deploy. Use that URL as `FASTAPI_URL` in the companion R Shiny dashboard.

---

### 📡 Option 5 — Pub/Sub + Dataflow Streaming Pipeline (v3.0.0 — superseded by v3.1.0 Cloud Run poller)

> **As of v3.1.0 (2026-05-25), the production streaming path is the Cloud Run `gbfs-poller` service driven by Cloud Scheduler every 5 minutes.** It writes directly to a BigQuery 7-day-partitioned `station_snapshots` table at zero always-free-tier cost. See `pipeline/gbfs_poller_service.py` + `Dockerfile.poller`. The Dataflow path below is retained for reference and remains runnable, but you should not need to launch it for the dashboard to receive live data.

The legacy streaming pipeline polls live GBFS bike-station feeds, publishes to Cloud Pub/Sub, and runs an Apache Beam job that aggregates 5-minute windows into BigQuery.

#### Step 1 — Install pipeline dependencies

```bash
pip install -r requirements-pipeline.txt
```

#### Step 2 — Run the GBFS poller locally (no GCP account required)

```bash
# USE_PUBSUB=false → prints station JSON to stdout instead of publishing to Pub/Sub
USE_PUBSUB=false python -m pipeline.gbfs_to_pubsub
```

Each poll round emits one JSON line per station across NYC, DC, London, and Chicago.

#### Step 3 — Run the Beam pipeline locally with DirectRunner (zero GCP cost)

```bash
# DirectRunner uses synthetic test messages — no Pub/Sub or BigQuery credentials needed
python -m pipeline.dataflow_job --runner Direct
```

#### Step 4 — One-time GCP provisioning (required before DataflowRunner)

Run these `gcloud` commands once to create the cloud resources:

```bash
# Enable required APIs
gcloud services enable pubsub.googleapis.com dataflow.googleapis.com \
  bigquery.googleapis.com storage.googleapis.com --project bike-demand-ml-system

# Create Pub/Sub topic and subscription
gcloud pubsub topics create gbfs-bike-stations --project bike-demand-ml-system
gcloud pubsub subscriptions create gbfs-bike-stations-sub \
  --topic gbfs-bike-stations --ack-deadline 60 --project bike-demand-ml-system

# Create BigQuery dataset and GCS staging bucket
bq mk --dataset --project_id bike-demand-ml-system --location US bike_demand
gsutil mb -p bike-demand-ml-system -l us-central1 gs://bike-demand-staging

# Grant service account the required Dataflow roles
for ROLE in roles/pubsub.subscriber roles/pubsub.publisher \
  roles/bigquery.dataEditor roles/dataflow.worker roles/storage.objectAdmin; do
  gcloud projects add-iam-policy-binding bike-demand-ml-system \
    --member="serviceAccount:github-ci-sa@bike-demand-ml-system.iam.gserviceaccount.com" \
    --role="$ROLE"
done
```

#### Step 5 — Run on GCP Dataflow (~$0.05/hr; tear down after demo)

```bash
# Start the poller publishing to Cloud Pub/Sub
USE_PUBSUB=true python -m pipeline.gbfs_to_pubsub &

# Launch the Dataflow streaming job (runs until cancelled)
python -m pipeline.dataflow_job --runner DataflowRunner

# When done — find the job ID and cancel to stop billing
gcloud dataflow jobs list --project bike-demand-ml-system
gcloud dataflow jobs cancel <job-id> --region us-central1
```

> **Cost guard:** All development and testing uses `DirectRunner` (zero cost). Run `DataflowRunner` only for a short demo window (1–2 hours ≈ $0.10 total), then cancel. Pub/Sub polling at 4 cities × 60s interval stays well under the 10 GiB/month free tier.

---

### 📊 Option 6 — Weekly availability calibration (BigQuery)

Measures "Few / Plenty" bike-count thresholds and per-station drain rates from the last 7 days of `station_snapshots` and replaces two BigQuery tables (`availability_thresholds`, `station_drain_rates`). Needs Google Cloud credentials with BigQuery access (no key in the repo).

```bash
# Preview: prints scan bytes and row counts, writes nothing
python -m pipeline.run_availability_calibration --dry-run

# Real run (scheduled Mondays 03:00 UTC by GitHub Actions); trigger manually with:
gh workflow run availability-calibration.yml
```

> Cities with fewer than 3 well-covered days (and Paris and Seoul, which have no live feed) get a `source = "rule"` row with NULL thresholds; the dashboard computes its rule live. Each run replaces both tables, so a week without poller data quietly turns a city back into a rule row and removes its drain rates; the dashboard then falls back to its capacity rule and the city forecast. Reads one 7-day slice of five columns per run (~644 MB on 2026-12-03, ~837 MB on 2026-12-14; ~3.6 GB a month), far under the 1 TB/month free query tier.

---

## 🧪 Tests

```bash
# Train model artefacts first (required for full integration run)
python models/train.py

# Run the full test suite
pytest tests/
```

The suite has twelve modules (132 tests) — 64 for the ML inference API, data fetchers, the feature-importance export and the availability calibration, 63 for the `cost-audit` service and 5 for the billing kill switch. CI runs 127 of them; the 5 legacy Dataflow tests skip there because `requirements-pipeline.txt` is not installed:

| Module | Type | What it covers |
|---|---|---|
| `tests/test_features.py` | Unit | Temporal extraction, one-hot encoding, frozen schema guard (`test_feature_schema_is_frozen` — fails with retrain instructions if the column set changes), two train/serve tests (fields the live forecast lacks are never trained on and never change a prediction), and two `chronological_split` tests proving the hold-out is the newest rows in time whatever order the file is in |
| `tests/test_api.py` | Integration | `httpx.AsyncClient` against the live ASGI app: 200 for single record, 200 for batch, 422 for wrong type, 422 for missing required field |
| `tests/test_routing.py` | Unit | No-fallback guarantee: Paris/Chicago/NYC/DC route to their own artifacts; unknown city falls back to Seoul |
| `tests/test_model_accuracy.py` | Accuracy + size | Per-city gates (6 cities): trains a fresh RF from the committed CSV with the same `forest_settings()` the image uses, asserts RMSE < threshold **and** saved model size ≤ budget (25 MB; Paris 70 MB) so all six fit in the 512 MiB API. Marked `@pytest.mark.slow` — runs only in CI Job 6 |
| `tests/test_fetch_seoul.py` | Unit | Seoul source fetch: annual and monthly CSV layouts are both found, intermediate files are ignored, re-run guard prevents double counting |
| `tests/test_pipeline.py` | Unit + Pipeline | Legacy Dataflow path: GBFS/TFL snapshot schema, ParseMessage DoFn, DirectRunner end-to-end; auto-skipped unless `requirements-pipeline.txt` is installed |
| `tests/test_window_agg.py` | Unit | v3.1.0 poller: 5-minute window aggregator — empty input, single snapshot degenerate stats, multi-snapshot avg/min/max, multi-city/station keying, 2-decimal rounding parity with the Dataflow path |
| `tests/test_gbfs_poller_service.py` | Unit | v3.1.0 poller: FastAPI service contract — health endpoint, poller trigger response shape |
| `tests/test_availability_calibration.py` | Unit | Weekly availability calibration (12 tests, pure pandas, no BigQuery): empty-within-30-minutes flag and gap handling, covered-day guard, threshold clamping and measurement, busy hours, drain rates, and `build_tables` end to end from raw snapshots (measured vs rule rows, duplicates ignored) |
| `tests/test_export_feature_importance.py` | Unit | Feature-importance export for the Shiny dashboard: one-hot columns folded back to their source feature, output ordering |
| `tests/test_cost_audit.py` | Unit + Integration | `cost-audit` service: `evaluate_thresholds` (21 tests across 12 check domains, incl. Cloud Run memory errors, GBFS poller runaway/stale feed and failed checks), `format_alert_message` + `send_alert` + plain-English wording and urgency tags for every alert type (27 tests), 9 resource-reading functions with mocked GCP clients (13 tests), `audit()` HTTP handler integration (2 tests — healthy silent, tripped Slack call) |
| `tests/test_billing_kill_switch.py` | Unit | `billing-kill-switch` service with a fake billing client (5 tests): does nothing below 100% of budget, one failed unlink does not stop the others, already unlinked projects skipped, dry run changes nothing, malformed message acknowledged without a crash |

```bash
# Fast suite (schema, API, routing — excludes RMSE gates)
pytest tests/ -m "not slow"

# RMSE accuracy gates only (~5 min, 6 cities)
pytest -m slow tests/test_model_accuracy.py -v

# Pipeline tests (requires requirements-pipeline.txt)
pip install -r requirements-pipeline.txt
pytest tests/test_pipeline.py -v
```

CI has 7 jobs: Ruff lint → pytest (fast) → Docker build → push to GHCR → push to Artifact Registry and redeploy Cloud Run, plus **RMSE accuracy gates** (parallel to pytest, push to `main` only; since v4.6.1 both publish jobs wait for them, so a model that fails its gate is never deployed) and a runner pin guard. Pushes that change only Markdown or `docs/` skip CI (`paths-ignore`). The weekly availability calibration runs in its own workflow, not in CI.

---

## 📊 Model Performance

### Per-City RMSE

Artifacts stored at `models/artifacts/<city>/` — train each city with `python -m models.train --city <name> --data <path>`.

All RMSEs use a true chronological 80/20 split: rows are sorted by date and hour, the oldest 80% train the model and the newest 20% test it (`chronological_split` in `models/features.py`, shared by `train.py`, the retraining job and the CI gates). Figures are for the v4.6.1 models, which no longer use dew point, solar radiation or snowfall; every city is within 0.4% of v4.5.2. The v4.5.1 column shows the figures published before v4.5.2: five of the six CSVs were stored in `DD/MM/YYYY` text order and were not re-sorted, so that "newest 20%" was really days 25–31 of every month, an easier test than a genuinely unseen future period.

| City | Dataset | Rows | RMSE (bikes/hr) | v4.5.1 RMSE (unsorted split) | Test period | Model size | Top Feature | Status |
|------|---------|------|-----------------|-------------|-------------|-----------|-------------|--------|
| Seoul | Seoul OA-15182 + Open-Meteo | 35,063 | **1,635.16** | 1,363.03 | Mar–Dec 2025 | 255 MB → 20 MB | HOUR (0.53) | ✅ Trained |
| London | Kaggle London Bike Sharing | 17,414 | **312.92** | 312.75 (already time-ordered) | Aug 2016 – Jan 2017 | 125 MB → 10 MB | HOUR (0.72) | ✅ Trained |
| NYC | BigQuery `new_york_citibike` + Open-Meteo | 34,187 | **660.64** | 469.26 | Aug 2017 – May 2018 | 245 MB → 20 MB | HOUR (0.53) | ✅ Trained |
| Washington DC | Capital Bikeshare CSVs + Open-Meteo | 37,663 | **123.09** | 119.54 | Jun 2017 – Apr 2018 | 261 MB → 22 MB | HOUR (0.64) | ✅ Trained |
| Paris | Vélib' Métropole open data (MEAN scale) + Open-Meteo | 17,539 | **25.08** | 20.59 | Aug–Dec 2024 | 108 MB → 59 MB | HOUR (0.70) | ✅ Trained |
| Chicago | Divvy Bikes CSVs + Open-Meteo | 32,720 | **237.66** | 200.69 | Apr–Dec 2022 | 231 MB → 19 MB | HOUR (0.40) | ✅ Trained |

Model size is the uncompressed size of the unlimited v4.5.0 forest → the size-capped forest (v4.5.2; the v4.6.1 models are 37.4 MB for all six once compressed on disk).

### How this system handles changing trends

A true future hold-out exposed that demand levels move over time, and not in one direction. Average hourly demand by year:

| City | Yearly level | Shape |
|---|---|---|
| NYC | 923 → 1,136 → 1,585 → 2,140 (2014–2017) | steady growth, +20–35% a year |
| Seoul | 4,675 → 5,126 → 4,992 → 4,266 (2022–2025) | 15% fall in 2025 |
| Chicago | 413 → 409 → 640 → 647 (2019–2022) | one step up in 2021, then flat |
| DC, London, Paris | slow growth or roughly flat | stable |

A Random Forest cannot predict above the levels it trained on, so NYC's newest period is under-predicted by about 270 bikes/hr on average; NYC's source data also has no rows for Oct 2016 – Mar 2017. Six ways of handling this were tested on all six cities with the same true split (change in RMSE against the current model, measured 2026-12-03):

| Approach | Seoul | London | NYC | DC | Paris | Chicago |
|---|---|---|---|---|---|---|
| Drop the `year` feature | 0% | +1% | +60% | +12% | +3% | +35% |
| Predict relative to last year's level | +20% | +3% | +43% | 0% | −9% | +52% |
| Fit and extend a growth trend | +32% | +1% | −12% | −8% | −3% | +97% |
| Weight recent rows more | 0% | 0% | 0% | −1% | +1% | +2% |
| **Retrain every month on the newest data** | **−12%** | +1% | **−7%** | **−5%** | **−9%** | **−3%** |

Extending a fitted trend fixes NYC but doubles Chicago's error and misses Seoul's decline: a fixed trend formula fails as soon as the trend changes. Retraining on the newest data is the only approach that helps or holds in every city. The system's answer is therefore operational rather than a feature trick: **detect** the shift by monitoring each city's prediction bias against actual demand, and **respond** by retraining on fresh data, with the RMSE gate deciding promotion. The retraining job exists (paused at zero cost since June 2026); drift detection and the retraining policy are the v4.7.0 roadmap item. The practical limit for a public-data system is how often each source publishes new trip data.

**Model size (v4.5.1):** unlimited 100-tree forests grew one leaf per training row and reached ~1.2 GB for six cities, which crashed the 512 MiB Cloud Run instance on every `/predict`. `forest_settings()` in `models/train.py` now trains 50 trees with at least 5 rows per leaf (Paris: 100 trees, depth ≤ 15, because its small normalised values lose the most from coarser leaves). With all six loaded the API peaks at ~320 MiB in a 512 MiB Linux container; model files are also saved compressed (153 → 38 MB on disk) because Cloud Run counts cached file data toward the limit. The coarser leaves also regularise the forest, which is why four cities got slightly more accurate.

NYC is the most hour-driven city after London, Paris and DC — HOUR accounts for 53% of feature importance, reflecting New York's dense commuter cycling pattern. Its RMSE is the highest relative to demand because of the growth trend above.

London's model is dominated by HOUR (0.72), reflecting London's strong commuter cycling pattern. VISIBILITY is missing from the source and filled with a constant, so the model cannot learn from it.

Washington DC's RMSE of 123.09 is among the lowest — Capital Bikeshare is a smaller system than NYC, so absolute hourly counts are lower. HOUR dominates (0.64), consistent with a strong commuter pattern.

Paris RMSE (25.08) is low because the Vélib' source data uses a normalised MEAN station counter (individual station average ~50–500 bikes/hr), not city-wide summed volume. The v4.3.0 timezone fix (mirroring the Seoul precedent) aligned trips to Paris-local wall-clock time so the join with Open-Meteo weather is hour-accurate; the same release dropped 2022 source data as a data-quality gate after the export was found to peak 2h later than 2023+2024 in both AM and PM rush across DST seasons (root cause not identified). HOUR dominance is 0.70 — the same family of commuter-driven patterns seen in London (0.72), DC (0.64), NYC (0.53), and Seoul (0.53).

See `data/prepare_city_data.py` for London column-mapping and NYC BigQuery SQL + `data/fetch_nyc_weather.py` / `data/fetch_dc_weather.py` for the Open-Meteo join scripts.

### Seoul — Random Forest Regressor

| Metric | Value |
|---|---|
| Algorithm | Random Forest Regressor (`n_estimators=50`, `min_samples_leaf=5`, `random_state=42`) |
| RMSE | **1,635.16** |
| MAE | **988.17** |
| MSE | 2,673,762.53 |
| Train / Test split | Chronological 80/20, sorted by time — oldest 80% → train, newest 20% (Mar–Dec 2025) → test |
| Train / Test rows | 28,050 / 7,013 |
| Data source | Seoul OpenData OA-15182 따릉이 per-trip log + Open-Meteo historical weather (Jan 2022 – Dec 2025) |
| Scaling | None (RF is scale-invariant — scaling removed from pipeline) |

### Top Feature Importances

| Rank | Feature | Importance |
|---|---|---|
| 1 | `HOUR` | 0.531 |
| 2 | `TEMPERATURE` | 0.217 |
| 3 | `RAINFALL` | 0.094 |
| 4 | `dayofweek` | 0.077 |
| 5 | `HUMIDITY` | 0.025 |
| 6 | `WIND_SPEED` | 0.014 |
| 7 | `SEASONS_Winter` | 0.011 |
| 8 | `day` | 0.011 |
| 9 | `month` | 0.008 |
| 10 | `year` | 0.007 |

**Key insight surfaced by the model:** `HOUR` dominates the forecast (0.53), with `TEMPERATURE` (0.22) and `RAINFALL` (0.09) the strongest weather signals — a different shape from the prior UCI 2017–2018 baseline (TEMPERATURE 0.40, HOUR 0.29), which captured a single year of a then-young system. The new 4-year window (2022–2025) reflects a mature, commuter-driven Seoul fleet at ~7× the previous trip volume, so the hour-of-day signal dominates the same way it does in NYC (HOUR 0.53), DC (HOUR 0.64), and London (HOUR 0.72). `VISIBILITY` drops out of the top 10 because Open-Meteo returns a near-constant value (2000) for Seoul — the Random Forest correctly identifies it as non-informative.

### NYC — Random Forest Regressor

| Metric | Value |
|---|---|
| Algorithm | Random Forest Regressor (`n_estimators=50`, `min_samples_leaf=5`, `random_state=42`) |
| RMSE | **660.64** |
| MAE | **431.16** |
| MSE | 436,448.09 |
| Train / Test split | Chronological 80/20, sorted by time — oldest 80% → train, newest 20% (Aug 2017 – May 2018) → test |
| Train / Test rows | 27,349 / 6,838 |
| Data source | BigQuery `new_york_citibike.citibike_trips` (2014–2018) + Open-Meteo historical weather |
| Rows | 34,187 hourly observations |

### NYC Top Feature Importances

| Rank | Feature | Importance |
|---|---|---|
| 1 | `HOUR` | 0.531 |
| 2 | `TEMPERATURE` | 0.219 |
| 3 | `year` | 0.092 |
| 4 | `dayofweek` | 0.081 |
| 5 | `HUMIDITY` | 0.022 |
| 6 | `RAINFALL` | 0.022 |
| 7 | `month` | 0.013 |
| 8 | `day` | 0.007 |
| 9 | `WIND_SPEED` | 0.006 |
| 10 | `SEASONS_Autumn` | 0.004 |

**Key insight:** NYC's HOUR dominance (0.53 vs 0.29 for the old UCI Seoul baseline) reflects the intensity of New York's commuter cycling peaks. `year` ranks 3rd (0.09) — a strong growth trend as Citi Bike expanded from 2014 to 2018 — which Seoul and London don't show as prominently. The same trend is why the true future hold-out is hard for NYC: tree splits on `year` cannot go beyond the last year seen, so the model under-predicts the newest months (see [How this system handles changing trends](#how-this-system-handles-changing-trends)).

### Washington DC — Random Forest Regressor

| Metric | Value |
|---|---|
| Algorithm | Random Forest Regressor (`n_estimators=50`, `min_samples_leaf=5`, `random_state=42`) |
| RMSE | **123.09** |
| MAE | **74.74** |
| MSE | 15,151.10 |
| Train / Test split | Chronological 80/20, sorted by time — oldest 80% → train, newest 20% (Jun 2017 – Apr 2018) → test |
| Train / Test rows | 30,130 / 7,533 |
| Data source | Capital Bikeshare CSVs (2014–2018) + Open-Meteo historical weather |
| Rows | 37,663 hourly observations |

### Washington DC Top Feature Importances

| Rank | Feature | Importance |
|---|---|---|
| 1 | `HOUR` | 0.637 |
| 2 | `TEMPERATURE` | 0.183 |
| 3 | `dayofweek` | 0.081 |
| 4 | `HUMIDITY` | 0.039 |
| 5 | `RAINFALL` | 0.019 |
| 6 | `year` | 0.011 |
| 7 | `day` | 0.009 |
| 8 | `month` | 0.008 |
| 9 | `WIND_SPEED` | 0.007 |
| 10 | `SEASONS_Spring` | 0.002 |

**Key insight:** DC's RMSE (123.09) is the lowest among the city-wide-volume models (Paris uses a normalised per-station scale) because Capital Bikeshare's hourly volumes are smaller than NYC's, making the absolute error lower. HOUR dominates even more strongly (0.64) — DC's commuter pattern is highly regular. `year` ranks 6th (0.01), unlike NYC's 3rd (0.09), because DC's system was already mature by 2014; its error rose only 3% on the true future hold-out.

---

## 🧪 Smoke-Test Evidence

End-to-end verification against a freshly trained model running behind `uvicorn`:

| Scenario | Input | Predicted Demand |
|---|---|---|
| Single record — winter 8 AM | `TEMP=-5.2`, `HOUR=8`, `SEASONS=Winter` | **1570.08** bikes (v4.6.1 model; 1446.74 on v4.5.2, 1557.20 on v4.5.1, 1570.26 on v4.5.0) |
| Batch — summer rush hour | `HOUR=18`, `SEASONS=Summer`, `TEMP=24.3` | **16731.78** bikes (measured on the v4.5.0 model) |
| Batch — summer 03:00 | `HOUR=3`, `SEASONS=Summer`, `TEMP=18.2` | **1066.15** bikes (measured on the v4.5.0 model) |
| Malformed input | `HOUR="not-an-int"` | **HTTP 422** (Pydantic validation rejected; re-checked on v4.5.1) |

The ~16× spread between summer rush and middle-of-night confirms the model captures the strong hour-of-day signal seen in feature importances, and the Pydantic 422 confirms the API boundary rejects invalid types before they reach the model.

---

## 🧩 Key Concepts Implemented

- Train vs. inference separation with a shared feature pipeline
- Reproducible feature-schema persistence, with training limited to inputs available at prediction time (no train/serve skew from missing weather fields)
- Service-layer pattern (decouples API from ML logic)
- Lazy singleton artifact loading (no import-time crashes when artifacts are missing)
- Pydantic v2 input validation at the API boundary
- Tree-model awareness — no scaling overhead since RF is scale-invariant
- Honest, reproducible metric reporting (RMSE in target units)

---

## ⚠️ Known Limitations

- ~~No `requirements.txt` / `pyproject.toml` yet~~ — pinned in `requirements.txt` ✅
- ~~No automated test suite (unit / integration)~~ — `tests/` with pytest + httpx ✅
- ~~No CI/CD pipeline (GitHub Actions)~~ — lint → test → docker build on every push ✅
- ~~No Dockerfile or containerised deployment~~ — `Dockerfile` + `docker-compose.yml` ✅
- ~~No hyperparameter tuning (GridSearch / Optuna)~~ — **v4.0.0 shipped:** `pipeline/retrain_job.py` runs a 6-combo `n_estimators` × `max_features` sweep per city weekly on Vertex AI with an RMSE gate before promoting to MLflow Production ✅ (GridSearch/Optuna not currently used; the sweep is sufficient at portfolio scale)
- ~~No experiment tracking (MLflow / Vertex AI)~~ — **v4.0.0 shipped:** `pipeline/retrain_job.py` weekly sweep + GCS-backed MLflow + RMSE gate; **4 of 6 cities** live in MLflow Production registry (Seoul / London / NYC / DC). Paris and Chicago were open promotion candidates. *(Deactivated June 2026 — portfolio mode; GCS mlflow/ prefix deleted, Cloud Scheduler removed. Re-enable by redeploying `bike-demand-trigger` and restoring the cron.)* ✅
- **Paris 2022 source export dropped as a data-quality gate** — the 2022 export from opendata.paris.fr peaks 2h later than 2023+2024 in both AM and PM rush hours and is DST-consistent within 2022, which rules out a time-zone parsing cause on our side. 33% of available Paris source rows filtered out in v4.3.0 via a single reversible block in `data/fetch_paris_weather.py`. Root cause not identified (a source-export quirk or a genuine 2022 behaviour shift); revisit if it is found or upstream publishes a correction.
- ~~"Chronological" split was not time-ordered for five cities~~ — five CSVs were stored in `DD/MM/YYYY` text order and never re-sorted, so the hold-out was days 25–31 of every month and published RMSEs were 3–41% optimistic. **v4.5.2:** `chronological_split` sorts by time first, guarded by two tests; honest RMSEs published ✅
- **Holidays are not sent by the dashboard** — it always sends "No Holiday" because no holiday calendar is loaded. Replaying London's hold-out that way raises RMSE 8% (312.75 → 337.64 on the v4.5.2 model). Next step: a per-city holiday calendar in the client
- **No drift detection or retraining policy yet** — no scheduled job compares each city's predictions with actual demand or live weather with the training baseline, and the retraining job is paused. Demand levels do shift (NYC growth, Seoul's 2025 fall, Chicago's 2021 step), and the measured answer is monitoring plus retraining on fresh data (see [How this system handles changing trends](#how-this-system-handles-changing-trends)). Targeted in v4.7.0.
- **NYC source data gap** — the BigQuery `new_york_citibike` export has no rows for Oct 2016 – Mar 2017, so the model never sees a 2017 winter.
- **Availability calibration sees only 7 days** — `station_snapshots` keeps 7 days, so thresholds and drain rates are weekly averages that miss one-off events. Every run so far (latest 2026-12-14, 6 days of data) measured red 0 / green 3 bikes in all four polled cities, the lowest values the job allows; the numbers are real and can move with the season. Paris and Seoul are not polled and always use the dashboard's capacity rule
- ~~API instance ran out of memory on every `/predict`~~ — unlimited forests needed 515–766 MiB in a 512 MiB Cloud Run instance, so each request killed the instance and the next one cold-started (3–8 s per city). **v4.5.1:** size-capped forests stored compressed (38 MB on disk for six), verified on Cloud Run with zero memory-limit errors, guarded by a CI size gate ✅
- No request authentication or rate-limiting on the API. Production option: Google Cloud API Gateway with API keys in front of Cloud Run, plus Cloud Armor rate limiting
- ~~No structured logging or observability hooks~~ — structured JSON → Cloud Logging + Prometheus `/metrics` shipped in v2.1.0 ✅
- ~~Dataflow streaming pipeline has no always-free tier (~$0.05/hr on e2-medium) — run only for demos~~ — **Superseded 2026-05-25 by v3.1.0:** Cloud Run `gbfs-poller` + Cloud Scheduler (every 5 min) + BigQuery 7-day partitioned `station_snapshots` table replaces the Dataflow path at zero always-free-tier cost ✅

---

## 📈 Scaling Considerations

The Seoul pipeline processes ~31 GB of raw per-trip CSVs (48 months × ~640 MB) into a 35,063-row hourly dataset via a single Python script that streams each month, aggregates in memory with pandas, and joins Open-Meteo weather. This is deliberate: at portfolio scale, a transparent script beats opaque infrastructure for showing the actual data work. The table below names the heavier alternatives I would reach for at each step-change in data volume or team size.

| Tier | Pattern | When to adopt | Currently in this repo |
|---|---|---|---|
| 1 | **Single-script aggregation** (download → pandas → CSV) | < ~100 GB raw, single contributor, single training window | ✅ Seoul, Paris, Chicago, DC |
| 2 | **DVC + cloud object store** (raw + processed versioned outside Git) | Raw approaching laptop disk capacity, or shared across machines | — |
| 3 | **Lakehouse format** (Iceberg / Delta on S3/GCS) | Multiple contributors, multiple training windows, time-travel needed | — |
| 4 | **Warehouse-native** (BigQuery / Snowflake; query in place, no raw materialisation) | Source data already lives in a warehouse | ✅ NYC (BigQuery `new_york_citibike`) |

For Seoul specifically, **Tier 4 isn't available** — Seoul's 따릉이 data is published as monthly per-trip ZIPs on data.seoul.go.kr, not as a warehouse-native dataset. Tier 1 (a script committed to git, raw ZIPs gitignored, the durable artifact is the code) is the right level of investment for this scale. Tier 2 (DVC) becomes worth the operational overhead when reproducibility crosses machines — at the point a second contributor joins or training kicks off on rented compute.

For NYC, the inverse logic applies — Citi Bike publishes a 17-year history into a BigQuery public dataset, so the script issues a SQL aggregation and only the result lands locally. The right tier is the one that matches the source's distribution model, not the one that looks most impressive on a diagram.

---

## 🔜 Roadmap

### ✅ Foundation — Complete

1. ~~Pin dependencies (`requirements.txt`)~~ ✅
2. ~~Automated tests + CI/CD via GitHub Actions~~ ✅
3. ~~`Dockerfile` + `docker-compose.yml`~~ ✅

### Phase 2 — Multi-City Training ✅ (infrastructure complete)

- [x] `models/train.py` — `--city` + `--data` CLI args; artifacts to `models/artifacts/<city>/`
- [x] `models/predict.py` — `load_artifacts(city)` reads from `models/artifacts/<city>/`
- [x] `services/predictor.py` — per-city lazy cache `Dict[str, tuple]`
- [x] `api/app.py` — `city: str = "Seoul"` field on `PredictionRequest`; lowercase routing
- [x] `data/prepare_city_data.py` — London column-map + NYC BigQuery SQL utility
- [x] README: multi-city RMSE table (Seoul trained; London + NYC pending data download)
- [x] Download London data (`london_merged.csv` from Kaggle) → `prepare_london()` → `data/processed/london_bike_sharing.csv`
- [x] Train London model — RMSE 316.56 bikes/hr (chronological split); artifacts at `models/artifacts/london/`
- [x] Build NYC joined dataset (BigQuery trips + Open-Meteo weather) and run `prepare_nyc_from_joined()`
- [x] Train NYC model; populate RMSE table entry
- [x] Add `prepare_dc_from_joined()` + `data/fetch_dc_weather.py` for Capital Bikeshare
- [x] City slug map in `services/predictor.py` — fixes "new york" → nyc routing + adds "washington dc" → dc
- [x] Download Capital Bikeshare CSVs (2014–2018) → `data/raw/dc/trips/` and run `python data/fetch_dc_weather.py`
- [x] Train DC model — RMSE **119.31** bikes/hr (chronological split); artifacts at `models/artifacts/dc/`
- [x] Populate Washington DC RMSE table entry

### Phase 3 — Cloud Run Deployment ✅ Done (v2.0.0)

- [x] Bake all 6 city model artifacts into Docker image at build time (no runtime volume mount) — `Dockerfile:28-33` runs `python -m models.train` once per city during the image build
- [x] `docker-compose.yml` — removed volume mount; image is self-contained
- [x] GitHub Actions Job 4 — builds and pushes to GHCR using `GITHUB_TOKEN` (no manual secrets required)
- [x] GitHub Actions Job 5 — builds and pushes to Artifact Registry (`us-central1-docker.pkg.dev/bike-demand-ml-system/bike-demand-repo/`) + redeploys Cloud Run on every merge to main; uses `GCP_SA_KEY` secret
- [x] `gcloud run deploy` executed — Cloud Run live at `https://bike-demand-api-76372oragq-uc.a.run.app` (URL stable; changes only if service is deleted and recreated)
- [x] Health check confirmed: `{"message":"Bike Demand Prediction API is running"}`
- [x] Companion Shiny repo `model_prediction.R` updated with Cloud Run URL in `FASTAPI_URL` comment

### Phase 6 — Observability ✅ **(v2.1.0 — shipped)**

- [x] Structured JSON logging in `services/predictor.py` — city, inputs_hash, n_records, latency_ms → Cloud Logging (stdout, free)
- [x] `/metrics` endpoint via `prometheus-fastapi-instrumentator` — Prometheus text format, pure HTTP, no GCP cost

### Phase 4 — Pub/Sub + Dataflow Pipeline ✅ **Done (v3.0.0 — 2026-05-15)**

- [x] `pipeline/gbfs_to_pubsub.py` — GBFS poller every 60s; `USE_PUBSUB=false` prints to stdout locally
- [x] `pipeline/dataflow_job.py` — Apache Beam: Pub/Sub → 5-min FixedWindows → BigQuery `station_snapshots`
- [x] `config/gcp_config.yaml` — project ID, topic, BQ dataset, Dataflow config (e2-medium, us-central1-f), GBFS city URLs
- [x] `requirements-pipeline.txt` — `apache-beam[gcp]`, `google-cloud-pubsub`, `pyyaml` (separate from inference image)
- [x] `tests/test_pipeline.py` — 5 tests: GBFS schema, TFL schema, ParseMessage (valid + invalid), DirectRunner end-to-end
- [x] GCP provisioning — Pub/Sub topic/sub, BigQuery dataset `bike_demand`, GCS bucket `gs://bike-demand-staging`, IAM roles
- [x] End-to-end verified — `bike_demand.station_snapshots`: nyc 6,624 rows, first_window 2026-05-15 13:05:00 UTC ✅
- Unlocks companion Shiny repo Phase 7F (v1.2.0) ✅

### Phase 5 — Vertex AI + Experiment Tracking ✅ **Done (v4.0.0 — 2026-05-17)**

- [x] `pipeline/retrain_job.py` — Vertex AI CustomJob: CSV → chronological split → 6-combo hyperparameter sweep → MLflow → RMSE gate (3% threshold) → Model Registry promotion
- [x] `pipeline/vertex_trigger.py` — Cloud Run HTTP endpoint: POST → submit CustomJob async; `aiplatform_v1.JobServiceClient` with `scheduling.timeout: 1800s` server-side billing cap
- [x] `Dockerfile.training` + `requirements-vertex.txt` — training container; `python -m pipeline.retrain_job` CMD; CI Job 6 green ✅
- [x] `config/gcp_config.yaml` — `vertex_ai:` (job_timeout_seconds: 1800, n1-highmem-2) + `mlflow:` + `retraining:` blocks
- [x] `models/train.py` — chronological 80/20 split (correctness fix; rows were not sorted by time until v4.5.2); MAE metric added
- [x] `.github/workflows/ci.yml` — Job 6: build + push `bike-demand-training` to GAR on merge to main *(removed 2026-06-01 with the retraining pause, `6a08324`)*
- [x] GCP provisioned — Vertex AI API enabled; `vertex-sa` SA + IAM; `bike-demand-trigger` Cloud Run live; Cloud Scheduler (Sundays 02:00 UTC); Cloud Monitoring email alerts (log-based)
- [x] Task 9 verification — manual Vertex AI job ran ~10 min; 4 of 6 cities (Seoul / London / NYC / DC) in MLflow Production registry at v4.0.0 cut-off; `gs://bike-demand-staging/mlflow/mlflow.db` uploaded; 47 model artifacts in GCS. Paris and Chicago promotion is open candidate (b) in PROJECT-STATUS.md Next Step
- [x] GitHub release v4.0.0 published (2026-05-17)

### Phase 8 — Cloud Run GBFS Poller ✅ Done (v3.1.0 — 2026-05-25)

Replaces the paused Dataflow streaming path with a zero-always-free-tier Cloud Run service. Driven by Cloud Scheduler every 5 minutes; writes to a BigQuery 7-day partitioned `station_snapshots` table; consumed by the companion R Shiny dashboard's GCP Stream tab.

- [x] `requirements-poller.txt` — slim deps (fastapi, uvicorn, google-cloud-bigquery, httpx) separated from inference + Vertex training images
- [x] `pipeline/window_agg.py` — pure-Python helper: groups GBFS snapshots by (city, station_id, station_name) and computes avg/min/max bike counts + snapshot count per 5-minute window; mirrors the Dataflow `WindowedAgg` rounding behaviour (2 decimal places)
- [x] `pipeline/gbfs_poller_service.py` — FastAPI Cloud Run app: GET `/health`, POST `/poll` triggers a 5-minute window collection across all configured cities → window_agg → BigQuery load job (free batch load)
- [x] `Dockerfile.poller` — slim python:3.11-slim image; non-root user; only the poller's deps installed
- [x] `tests/test_window_agg.py` — 5 unit tests on the aggregator (empty input, single snapshot, multi-snapshot avg/min/max, multi-city/station keying, 2-decimal rounding parity)
- [x] `tests/test_gbfs_poller_service.py` — 3 tests on the FastAPI service contract
- [x] GCP provisioned — `gbfs-poller` Cloud Run service deployed to `us-central1`; `gbfs-poller-cron` Cloud Scheduler job (every 5 min); BigQuery `station_snapshots` table re-partitioned with a 7-day expiry; service account + IAM bindings
- [x] End-to-end verified — 6,032 rows / 5-minute window across NYC / DC / London / Chicago; GCP Stream tab in the companion R Shiny dashboard now streams within ~10 min of scheduler start
- [x] Paused June 2026 (zero-cost hold; service and image later deleted) → **restarted 2026-11-27** with hard runaway limits: max 1 instance, concurrency 1, 60 s request timeout, 1 vCPU / 512 MiB, scale-to-zero, private (OIDC invoker only); scheduler attempt deadline 60 s with no retries. First poll 3.6 s, 6,278 rows. Worst case with these limits is bounded at ~60 s × 288 polls/day, and the daily cost-audit alerts long before that (see Phase 9). Estimated cost ₹1–3/month (registry storage only; Cloud Run, Scheduler and BigQuery within free tiers)
- **To pause again:** `gcloud scheduler jobs pause gbfs-poller-cron --location=us-central1` and set `gbfs_poller_expected_on=False` in `cost-audit/thresholds.py`. **To restart after a full teardown:** build and push `Dockerfile.poller` to `bike-demand-repo/gbfs-poller`, deploy `gbfs-poller` with the limits above and `--service-account gbfs-poller-sa`, grant that service account `roles/run.invoker` on the service, then `gcloud scheduler jobs resume gbfs-poller-cron --location=us-central1`
- [x] CI hotfix `7d43a81` — removed unused `import pytest` in `tests/test_window_agg.py` that gated Ruff lint for 4 commits running
- [x] Cost optimization (2026-05-28) — `/poll` now takes a **single snapshot per 5-minute window** (`POLL_ITERATIONS=1`), down from 5 polls with 4×60s in-request sleeps. Cloud Run billed the full ~248s/run on 1 vCPU (~$46/mo, over the always-free tier); each run is now ~4s. The dashboard's min/max ribbon is driven by cross-station spread (the Shiny query takes `MIN`/`MAX` across stations), not intra-window time samples, so a single snapshot per station is visually identical. `window_agg` is unchanged — it already returns degenerate avg=min=max stats for a one-sample window.

### Phase 9 — Automated Cost Audit ✅ Done (v4.4.0 — 2026-05-29)

A daily read-only audit that catches resource accumulation (registry bloat, forgotten VMs, growing BQ/GCS, unexpected services, Vertex endpoints) and month-to-date overspend early — built so the automation itself **cannot** add cost. Born from the Artifact Registry silently growing to ~38 GB / 140 image versions because CI pushed an image on every commit with nothing pruning them.

- [x] `cost-audit/thresholds.py` — pure `evaluate_thresholds(readings)`: tunable threshold config + per-domain alert logic; no GCP calls (trivially unit-testable)
- [x] `cost-audit/checks.py` — 7 read-only resource readers at ship (Artifact Registry, Compute, Vertex via REST, BigQuery storage + MTD billing query, GCS, Cloud Run via REST), 8 since 2026-11-26 (+ Cloud Run memory-limit errors via Cloud Logging), 9 since 2026-11-27 (+ GBFS poller calls, runtime and data freshness); each independent so one failed read never aborts the scan
- [x] `cost-audit/notify.py` — `format_alert_message` (Slack mrkdwn) + `send_alert` (incoming-webhook POST)
- [x] `cost-audit/main.py` — functions-framework HTTP handler: runs all checks, evaluates, posts to Slack **only on breach** (silent on healthy days), always returns 200, `DRY_RUN` support
- [x] `tests/test_cost_audit.py` — 26 tests at v4.4.0 ship (11 threshold eval + 4 notify + 9 mocked check functions + 2 handler integration); 32 after the 2026-11-26 memory-error check (+2 check, +3 threshold, +1 notify); 42 after the 2026-11-27 poller check (+2 check, +7 threshold, +1 notify); 60 after the same day's plain-English alert wording (+18 notify); 63 after urgency tags (+3 notify); still 63 after the 2026-12-03 email layout (summary and handler tests rewritten for the markdown blocks and JSON log line)
- [x] Cloud Run memory-error check (2026-11-26, after v4.5.1) — `check_cloud_run_memory_errors()` counts "Memory limit of … exceeded" log entries per service over 24 h via the Cloud Logging REST API and alerts on any; a check that raises now posts a `check_failed` alert instead of silently looking healthy. Needs `roles/logging.viewer` on `cost-audit-sa` and a redeploy of `cost-audit` to go live
- [x] GBFS poller check (2026-11-27, poller restart) — `check_gbfs_poller()` reads the poller's Cloud Run request logs (calls + summed latency) and the newest `station_snapshots` row; alerts on > 320 calls/day (schedule = 288), > 2,880 s runtime/day (normal ~1,150 s; free tier ends near ~5,500 s), or data older than 60 min (silent stop). Live on `cost-audit-00009-7xm`; first run read 2 calls, 4 s, data 4 min old → no poller alert
- [x] Plain-English alerts + email (2026-11-27) — every alert type now carries an urgency tag (Act now / Check soon / Can wait) and says what happened, why it matters and what to do, in Slack and by email; the email adds a short intro, the tag key and console links. The email comes from a Cloud Monitoring log-based alert policy ("cost-audit found a problem") that matches the audit's `Audit complete: N threshold(s) tripped || <summary>` line and copies the count and summary into the subject and body, so it arrives even when Slack is open elsewhere. Cost: free until at least 2027-09-01, then $0.35/month for the policy
- [x] Email layout (2026-12-03) — the one-line summary read as clutter, so each problem is now its own block in the email: a bold numbered tag line, then "Why it matters" and "What to do" on separate lines, under headed sections with named links. `main.py` writes the audit line as one JSON log entry (Cloud Run splits plain output at every newline), and the policy reads `jsonPayload.message`; its documentation text now lives in `cost-audit/email_alert_template.md`. Tested with a temporary policy and one synthetic log entry before switching the live policy; live on `cost-audit-00012-gg7`. Google always shows the extracted summary once more as a grey label chip at the top; that part of the email can't be changed
- [x] GCP provisioned — private `cost-audit` Cloud Run service (`maxScale=1`, read-only `cost-audit-sa`); `cost-audit-cron` Cloud Scheduler (daily 09:00 UTC, OIDC); Slack webhook URL in Secret Manager
- [x] Cost-safety — Scheduler-triggered (not Pub/Sub-push, structurally avoids the kill-switch retry-storm); all free-tier reads; no Cloud Monitoring custom-metric writes; ~450 vCPU-sec/month vs 180k free
- [x] End-to-end verified — live run tripped 2 real registry-bloat thresholds and delivered the alert to Slack; delivery switched email → Slack incoming webhook (Microsoft app passwords require 2FA + consumer Outlook SMTP basic-auth is deprecated)

### v4.5.1 — Cloud Run Memory Fix ✅ Done (2026-11-26)

- [x] Root cause from Cloud Run logs: "Memory limit of 512 MiB exceeded with 515–766 MiB used" on every `/predict`; each request restarted the instance (≈40 s for the Shiny app's six city calls)
- [x] `models/train.py` — `forest_settings(city)`: 50 trees + 5-row leaf minimum (Paris: 100 trees, depth ≤ 15); six models ~1.2 GB → ~146 MB; RMSE equal or better in 4 of 6 cities, Paris +0.4%, DC +0.2%
- [x] `tests/test_model_accuracy.py` — gates use the same `forest_settings()` and add a per-city model-size budget (25 MB; Paris 70 MB)
- [x] Model files saved with `joblib` `compress=3` (153 → 38 MB, identical trees): Cloud Run's gen1 sandbox counts cached file data toward the limit — the size cap alone still hit 536 MiB on Cloud Run while the same image peaked at 320 MiB in a 512 MiB Docker container
- [x] Memory stays at 512 MiB, so no extra Cloud Run cost. Verified on revision `00112`: 12 `/predict` calls across all six cities, zero memory-limit errors, zero restarts; warm calls ~0.3 s per city (was 3–8 s)
- [x] `.dockerignore` excludes `mlruns/` and `data/raw/` — local builds sent ~24 GB of gitignored files to Docker and stalled; now ~70 s

### v4.5.2 — True Chronological Split ✅ Done (2026-12-03)

- [x] Found while preparing an evaluation write-up: five of six processed CSVs (Seoul, NYC, DC, Paris, Chicago) are in `DD/MM/YYYY` text order and the split never re-sorted them, so the "newest 20%" was days 25–31 of every month (only 2–5% of test rows were newer than every training row); London's CSV was already time-ordered
- [x] `models/features.py` — `chronological_split()` sorts by `DATE` then `HOUR` before holding out the newest 20%; `train.py`, `pipeline/retrain_job.py` and `tests/test_model_accuracy.py` all call it, so they cannot diverge again
- [x] `tests/test_features.py` — two tests: the hold-out is the newest rows whatever the file order, and hours are ordered within a day
- [x] Honest RMSE on a true future period: Seoul 1,363.03 → 1,637.84, NYC 469.26 → 661.78, DC 119.54 → 123.42, Paris 20.59 → 25.18, Chicago 200.69 → 237.87, London unchanged (312.75)
- [x] NYC investigated before resetting its CI limit (500 → 750): ridership growth the forest cannot extrapolate plus a source-data gap, not a pipeline fault
- [x] Six trend-handling approaches tested on all cities; monthly retraining is the only one that helps or holds everywhere → drift detection + retraining policy scheduled for v4.7.0
- [x] Models retrained (37.5 MB compressed for six, all within the size gate); `reports/feature_importance.csv` regenerated

### v4.6.0 — Station Availability Calibration ✅ Done (2026-12-04)

- [x] `pipeline/availability_calibration.py` — pure-pandas measurement: "empties within 30 min" outcome (gaps never bridged), ≥ 3 covered local days guard, Few / Plenty thresholds split by busy and normal hours, per-station hourly drain rates
- [x] `pipeline/run_availability_calibration.py` — `build_tables` (per-city, duplicates dropped, rule rows for unmeasured cities incl. Paris and Seoul) and a BigQuery job with `--dry-run`
- [x] `.github/workflows/availability-calibration.yml` — Mondays 03:00 UTC + manual trigger; `ubuntu-26.04`, pinned actions
- [x] `tests/test_availability_calibration.py` — 12 tests; full suite 125 passing
- [x] First manual workflow run against BigQuery (run `47096379196`, 2026-12-03, 11 min 38 s): 10,825,428 snapshot rows read (~644 MB scanned), `availability_thresholds` 6 rows (4 measured: NYC, DC, London, Chicago; Paris and Seoul rule rows), `station_drain_rates` 150,770 rows
- [x] Consumed by the Shiny dashboard v1.9.0 (Few bikes / Some / Plenty filter; Operator Empty soon / Balanced / Full soon)
- [x] GCP auth action pinned to a commit SHA in both workflows (security review)

### v4.6.1 — Train Only on Inputs the Forecast Can Supply ✅ Done (2026-12-19)

- [x] Found by replaying each hold-out with the values the dashboard really sends: dew point, solar radiation and snowfall always arrive as 0, which raised Seoul's RMSE 5.3% (1,637.84 → 1,724.18); the other cities barely moved
- [x] `models/features.py` — `NOT_AVAILABLE_LIVE` removes the three fields from training; the API still accepts them, so clients need no change
- [x] `tests/test_features.py` — two new tests (the fields are never trained on; sending 0 or real readings gives the same prediction); schema guard now 18 columns
- [x] All six cities retrained: Seoul 1,635.16, London 312.92, NYC 660.64, DC 123.09, Paris 25.08, Chicago 237.66; `reports/feature_importance.csv` regenerated
- [x] `.github/workflows/ci.yml` — GHCR and Cloud Run publishing now wait for the accuracy gates, which used to run beside them

### Phase 7 — Automated Test Suite ✅ Done (2026-05-18)

- [x] `pytest.ini` — register `slow` marker (`-m slow` excludes RMSE gate tests from fast CI job)
- [x] `tests/test_features.py` — `test_feature_schema_is_frozen`: frozen-set guard on 21 columns (18 since v4.6.1); failure message names all 6 cities + Vertex AI retrain steps
- [x] `tests/test_model_accuracy.py` — 6 `@pytest.mark.slow` RMSE gate tests (Seoul / London / NYC / DC / Paris / Chicago); same 80/20 split as `train.py` (shared `chronological_split` since v4.5.2)
- [x] `tests/test_routing.py` — 5 no-fallback routing tests: paris → paris, chicago → chicago, "new york" → nyc, "washington dc" → dc, unknown → seoul fallback; uses real sklearn RF + `tmp_path` to catch feature-alignment bugs
- [x] `.github/workflows/ci.yml` Job 6 (`accuracy`) — parallel to Job 2; runs `pytest -m slow` on push to main only; ~5 min wall time (6 RF training runs)

---

## 📂 Dataset

Six city datasets are normalised to a common 14-column Seoul schema before training. All processed files live in `data/processed/`.

| City | Source | Rows | Period | Notes |
|------|--------|------|--------|-------|
| **Seoul** | [Seoul OpenData OA-15182 따릉이 per-trip log](https://data.seoul.go.kr/dataList/OA-15182/F/1/datasetView.do) + [Open-Meteo](https://open-meteo.com/) | 35,063 | Jan 2022 – Dec 2025 | Monthly per-trip CSVs aggregated to hourly counts; weather joined via `fetch_seoul_weather.py` |
| **London** | [Kaggle London Bike Sharing](https://www.kaggle.com/datasets/hmavrodiev/london-bike-sharing-dataset) | 17,414 | Jan 2015 – Jan 2017 | 3 meteorological columns absent (zeroed) |
| **NYC** | [BigQuery `new_york_citibike`](https://console.cloud.google.com/marketplace/product/city-of-new-york/nyc-citi-bike) + [Open-Meteo](https://open-meteo.com/) | 34,187 | Jan 2014 – Dec 2018 | Trip counts from BigQuery; weather joined via `fetch_nyc_weather.py` |
| **Washington DC** | [Capital Bikeshare system data](https://capitalbikeshare.com/system-data) + [Open-Meteo](https://open-meteo.com/) | 37,663 | Jan 2014 – Dec 2018 | Trip counts aggregated from quarterly CSVs; weather joined via `fetch_dc_weather.py` |
| **Paris** | [Paris OpenData Vélib' Métropole counter ZIPs](https://opendata.paris.fr) + [Open-Meteo](https://open-meteo.com/) | 17,539 | 2023–2024 | Annual historical ZIPs (2023+2024); MEAN station counter scale; joined via `fetch_paris_weather.py`. 2022 export dropped in v4.3.0 as a data-quality gate (peaked 2h later than 2023+2024 in both AM and PM rush across DST seasons; root cause not identified; reversible). |
| **Chicago** | [Divvy Bikes system data](https://divvybikes.com/system-data) + [Open-Meteo](https://open-meteo.com/) | 32,720 | 2019–2022 | Quarterly CSVs (37/38 quarters; Q2-2019 skipped — different schema); joined via `fetch_chicago_weather.py` |

**Shared schema (14 columns):** `DATE`, `HOUR`, `TEMPERATURE`, `HUMIDITY`, `WIND_SPEED`, `VISIBILITY`, `DEW_POINT_TEMPERATURE`, `SOLAR_RADIATION`, `RAINFALL`, `SNOWFALL`, `SEASONS`, `HOLIDAY`, `FUNCTIONING_DAY`, `RENTED_BIKE_COUNT`

### Data terms and attribution

Each source keeps its own licence and terms; this project follows them and is not affiliated with or endorsed by any bike-share operator or transport authority. Operator names are used only to identify where the data comes from.

| Source | Terms |
|---|---|
| London live stations (TfL BikePoint) | Powered by TfL Open Data — [TfL Transport Data Service terms](https://tfl.gov.uk/corporate/terms-and-conditions/transport-data-service) (based on the Open Government Licence v2.0) |
| New York, Chicago, Washington DC (Citi Bike, Divvy, Capital Bikeshare) | Data provided by Lyft Bikes and Scooters, LLC under each system's data licence agreement (e.g. [Citi Bike](https://ride.citibikenyc.com/data-sharing-policy)); names and logos belong to their owners |
| Paris (Vélib' Métropole) | [Licence Ouverte / Open Licence (Etalab)](https://prim.iledefrance-mobilites.fr/en/apis/idfm-velib) |
| Seoul (Seoul Open Data Plaza) | Terms on the [dataset page](https://data.seoul.go.kr/dataList/OA-15182/F/1/datasetView.do) |
| Weather (Open-Meteo, OpenWeather) | Each provider's attribution terms ([Open-Meteo](https://open-meteo.com/), [OpenWeather](https://openweathermap.org/)) |

---

## 👤 Author

**Deepan Mehta**

- Data Analytics → Data Engineering → AI/ML Engineering
- Focused on building end-to-end data and ML systems combining analytics, automation, and deployment
- Experience in ETL pipelines, predictive modelling, and analytical databases

🔗 GitHub: [deepan-mehta-analytics](https://github.com/deepan-mehta-analytics)

---

## 📄 License

**All rights reserved.** © 2026 Deepan Mehta. The code is published for viewing only; no licence is granted to use, copy, modify or distribute it without written permission — see [LICENSE](LICENSE). Versions up to and including `2e29341` (release `v4.5.1`) were released under the MIT License, and copies of those versions stay under it.

---
