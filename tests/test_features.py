# ── Imports ───────────────────────────────────────────────────────────────
import pandas as pd                                           # DataFrame construction for test fixtures
import pytest                                                 # test framework and fixture decorator
from sklearn.ensemble import RandomForestRegressor            # tiny forest for the serving-input test

from models.features import NOT_AVAILABLE_LIVE, create_features, get_feature_target, chronological_split  # functions under test
from models.predict import predict                            # serving path, must ignore inputs the model never saw


# ── Frozen Feature Schema ─────────────────────────────────────────────────
# Update only after retraining all 6 city models + rebuilding the Vertex AI training container.
EXPECTED_COLUMNS = frozenset({                               # canonical column set from create_features + get_feature_target
    # ── Numeric weather features ──────────────────────────
    "HOUR", "TEMPERATURE", "HUMIDITY", "WIND_SPEED",         # core demand signals
    "VISIBILITY", "RAINFALL",                                # atmosphere and rain; dew point, solar and snow left out (v4.6.1)
    # ── Temporal features (derived by create_features) ────
    "year", "month", "day", "dayofweek",                     # date components parsed from DATE column
    # ── One-hot: SEASONS ──────────────────────────────────
    "SEASONS_Autumn", "SEASONS_Spring",                      # season dummies (Seoul schema)
    "SEASONS_Summer", "SEASONS_Winter",                      # all four seasons must be present
    # ── One-hot: HOLIDAY ──────────────────────────────────
    "HOLIDAY_Holiday", "HOLIDAY_No Holiday",                 # public holiday flag dummies
    # ── One-hot: FUNCTIONING_DAY ──────────────────────────
    "FUNCTIONING_DAY_No", "FUNCTIONING_DAY_Yes",             # system operational flag dummies
})


# ── Fixtures ──────────────────────────────────────────────────────────────

@pytest.fixture
def sample_df():
    """One-row DataFrame covering every input column; reused across all tests."""
    return pd.DataFrame([{                                    # wrap in list so DataFrame has one row
        "DATE": "01/06/2018",                                 # 1 June 2018 — Friday, predictable temporals
        "HOUR": 8,                                            # 8 AM
        "TEMPERATURE": 15.0,                                  # degrees Celsius
        "HUMIDITY": 60,                                       # percent
        "WIND_SPEED": 2.5,                                    # m/s
        "VISIBILITY": 1500,                                   # 10m units
        "DEW_POINT_TEMPERATURE": 7.0,                         # degrees Celsius
        "SOLAR_RADIATION": 0.8,                               # MJ/m^2
        "RAINFALL": 0.0,                                      # mm
        "SNOWFALL": 0.0,                                      # cm
        "SEASONS": "Summer",                                  # categorical season label
        "HOLIDAY": "No Holiday",                              # categorical holiday flag
        "FUNCTIONING_DAY": "Yes",                             # rental system is operational
        "RENTED_BIKE_COUNT": 500,                             # target; included for get_feature_target split
    }])


@pytest.fixture
def full_schema_df():
    """Multi-row DataFrame covering every categorical value so pd.get_dummies produces the full schema."""
    rows = []                                                 # accumulate one row per seasonal + holiday combo
    for season in ["Spring", "Summer", "Autumn", "Winter"]:  # all four seasons must be represented
        for holiday in ["Holiday", "No Holiday"]:            # both holiday states must be represented
            for func_day in ["Yes", "No"]:                   # both functioning-day states must be represented
                rows.append({                                 # one complete record per combination
                    "DATE": "01/06/2018",                    # fixed date — temporal values constant across rows
                    "HOUR": 8,                               # fixed hour
                    "TEMPERATURE": 15.0,                     # fixed numeric features
                    "HUMIDITY": 60,
                    "WIND_SPEED": 2.5,
                    "VISIBILITY": 1500,
                    "DEW_POINT_TEMPERATURE": 7.0,
                    "SOLAR_RADIATION": 0.8,
                    "RAINFALL": 0.0,
                    "SNOWFALL": 0.0,
                    "SEASONS": season,                       # varies per row — all four seasons present
                    "HOLIDAY": holiday,                      # varies per row — both states present
                    "FUNCTIONING_DAY": func_day,             # varies per row — both states present
                    "RENTED_BIKE_COUNT": 500,                # target column — required by get_feature_target
                })
    return pd.DataFrame(rows)                                # 16-row DataFrame covering all categorical combos


# ── Temporal Feature Extraction ───────────────────────────────────────────

def test_create_features_extracts_year(sample_df):
    """create_features must derive year from the DATE column."""
    result = create_features(sample_df.copy())                # apply feature engineering on a copy
    assert "year" in result.columns                           # year column must be present
    assert result["year"].iloc[0] == 2018                     # correct year from 01/06/2018


def test_create_features_extracts_month(sample_df):
    """create_features must derive month-of-year from the DATE column."""
    result = create_features(sample_df.copy())                # apply feature engineering on a copy
    assert "month" in result.columns                          # month column must be present
    assert result["month"].iloc[0] == 6                       # June is month 6


def test_create_features_extracts_day(sample_df):
    """create_features must derive day-of-month from the DATE column."""
    result = create_features(sample_df.copy())                # apply feature engineering on a copy
    assert "day" in result.columns                            # day column must be present
    assert result["day"].iloc[0] == 1                         # first of the month


def test_create_features_extracts_dayofweek(sample_df):
    """create_features must derive ISO weekday index from the DATE column."""
    result = create_features(sample_df.copy())                # apply feature engineering on a copy
    assert "dayofweek" in result.columns                      # dayofweek column must be present
    # 01/06/2018 is a Friday; pandas dt.dayofweek is Monday=0 … Friday=4
    assert result["dayofweek"].iloc[0] == 4                   # Friday maps to index 4


# ── One-Hot Encoding ──────────────────────────────────────────────────────

def test_get_feature_target_encodes_seasons(sample_df):
    """get_feature_target must one-hot encode the SEASONS column."""
    df = create_features(sample_df.copy())                    # derive temporal features first
    X, _ = get_feature_target(df)                             # split into features and target
    seasons_cols = [c for c in X.columns if c.startswith("SEASONS_")]  # collect SEASONS_ dummies
    assert len(seasons_cols) > 0                              # at least one SEASONS_ dummy must exist


def test_get_feature_target_encodes_holiday(sample_df):
    """get_feature_target must one-hot encode the HOLIDAY column."""
    df = create_features(sample_df.copy())                    # derive temporal features first
    X, _ = get_feature_target(df)                             # split
    holiday_cols = [c for c in X.columns if c.startswith("HOLIDAY_")]  # collect HOLIDAY_ dummies
    assert len(holiday_cols) > 0                              # at least one HOLIDAY_ dummy must exist


# ── Feature Schema Alignment ──────────────────────────────────────────────

def test_get_feature_target_removes_raw_date(sample_df):
    """get_feature_target must not include the raw DATE string in features."""
    df = create_features(sample_df.copy())                    # derive temporal features first
    X, _ = get_feature_target(df)                             # split
    assert "DATE" not in X.columns                            # raw date string must not leak into X


def test_get_feature_target_removes_target_from_X(sample_df):
    """get_feature_target must exclude RENTED_BIKE_COUNT from the feature matrix."""
    df = create_features(sample_df.copy())                    # derive temporal features first
    X, y = get_feature_target(df)                             # split into X and y
    assert "RENTED_BIKE_COUNT" not in X.columns               # target must not leak into features
    assert len(y) == len(df)                                  # y must have the same row count as input


def test_get_feature_target_includes_core_numerics(sample_df):
    """Feature matrix must include the core numeric weather and temporal columns."""
    df = create_features(sample_df.copy())                    # derive temporal features first
    X, _ = get_feature_target(df)                             # split
    expected = {                                              # minimum expected numeric columns
        "HOUR", "TEMPERATURE", "HUMIDITY", "WIND_SPEED",     # weather signals
        "year", "month", "day", "dayofweek",                  # temporal features derived by create_features
    }
    assert expected.issubset(set(X.columns))                  # all expected numerics must be present


# ── Schema Guard ──────────────────────────────────────────────────────────

def test_feature_schema_is_frozen(full_schema_df):
    """Feature column set must not change without retraining all city models."""
    df = create_features(full_schema_df.copy())              # derive temporal columns from DATE
    X, _ = get_feature_target(df)                            # one-hot encode and drop target + DATE
    assert set(X.columns) == EXPECTED_COLUMNS, (             # exact column set must match frozen schema
        "Feature schema changed. Before merging:\n"
        "  - retrain all 6 city models: seoul, london, nyc, dc, paris, chicago\n"
        "  - rebuild and push the Vertex AI training container (Dockerfile.training)\n"
        "  - verify RMSE gates still pass: pytest -m slow tests/test_model_accuracy.py"
    )


# ── Train/serve input parity ─────────────────────────────────

def test_features_the_forecast_cannot_supply_are_not_trained_on(full_schema_df):
    """The live weather forecast has no dew point, solar radiation or snowfall, so no model may learn from them."""
    X, _ = get_feature_target(create_features(full_schema_df))  # training matrix
    assert set(NOT_AVAILABLE_LIVE) == {"DEW_POINT_TEMPERATURE", "SOLAR_RADIATION", "SNOWFALL"}  # the three the client sends as 0
    assert not set(NOT_AVAILABLE_LIVE) & set(X.columns)       # none of them reaches the model


def test_prediction_ignores_fields_the_forecast_cannot_supply(full_schema_df):
    """A client sending 0 and a client sending real readings must get the same prediction."""
    df = full_schema_df.assign(                               # make the unavailable fields predictive in the history
        SOLAR_RADIATION=range(16), RENTED_BIKE_COUNT=[100 * i for i in range(16)])
    X, y = get_feature_target(create_features(df))            # training matrix and target
    model = RandomForestRegressor(n_estimators=3, random_state=0).fit(X, y)  # tiny forest, speed not accuracy
    record = df.drop(columns="RENTED_BIKE_COUNT").iloc[0].to_dict()  # one request row
    real = dict(record, SOLAR_RADIATION=3.1, DEW_POINT_TEMPERATURE=18.0, SNOWFALL=2.0)  # full readings
    zero = dict(record, SOLAR_RADIATION=0.0, DEW_POINT_TEMPERATURE=0.0, SNOWFALL=0.0)   # what the Shiny app sends
    columns = X.columns.tolist()                              # schema saved at training time
    assert predict([real], model, columns)[0] == predict([zero], model, columns)[0]  # identical forecast


# ── Chronological split ───────────────────────────────────────────────────

@pytest.fixture
def text_ordered_df(sample_df):
    """Ten days × two hours, stored in DD/MM/YYYY *text* order like 5 of the 6 city CSVs (v4.5.2 bug)."""
    base = sample_df.iloc[0].to_dict()                        # reuse every column from the one-row fixture
    days = pd.date_range("2018-01-01", periods=10, freq="D")  # 1–10 January 2018
    rows = [dict(base, DATE=d.strftime("%d/%m/%Y"), HOUR=h, RENTED_BIKE_COUNT=i)  # one row per day and hour
            for i, (d, h) in enumerate((d, h) for d in days for h in (8, 17))]    # target = true time position
    df = pd.DataFrame(rows)                                   # 20 rows in true time order
    df["DATE"] = df["DATE"].astype(str)                       # keep DATE as text, as in the CSVs
    return df.sort_values("DATE", kind="stable").reset_index(drop=True)  # text sort: 01/01, 02/01, … but by day-first string


def test_chronological_split_holds_out_the_newest_rows(text_ordered_df):
    """The test rows must be the newest 20% in time, whatever order the file is in."""
    shuffled = text_ordered_df.sample(frac=1, random_state=0)  # also prove it is independent of input order
    X_train, X_test, y_train, y_test = chronological_split(create_features(shuffled))  # function under test
    assert len(X_train) == 16 and len(X_test) == 4            # 80 / 20 of 20 rows
    assert y_train.max() < y_test.min()                       # every test row is later than every training row
    assert list(y_test) == [16, 17, 18, 19]                   # exactly the last two days, in time order


def test_chronological_split_respects_hour_within_a_day(text_ordered_df):
    """Rows on the same date are ordered by HOUR, so 17:00 is never trained on while 08:00 is tested."""
    flipped = text_ordered_df.sort_values(["DATE", "HOUR"], ascending=[True, False])  # 17:00 before 08:00 each day
    _, _, y_train, y_test = chronological_split(create_features(flipped), train_fraction=0.85)  # 17 train / 3 test rows
    assert list(y_test) == [17, 18, 19]                       # day 9 17:00, then day 10 08:00 and 17:00
    assert y_train.max() == 16                                # day 9 08:00 is the last training row
