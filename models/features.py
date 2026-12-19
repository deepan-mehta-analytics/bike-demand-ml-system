# ── Imports ────────────────────────────────────────────────────────────────
import pandas as pd                                          # DataFrame operations and datetime parsing


# ── Inputs Missing at Prediction Time ────────────────────────────────────────
# The OpenWeather forecast the dashboard sends has no dew point, solar radiation
# or snowfall, so those fields always arrive as 0. Models trained on real values
# then see inputs unlike their training data (train/serve skew): Seoul's RMSE rose
# 5.3% (1,637.84 -> 1,724.18). Leaving them out costs nothing (v4.6.1).
NOT_AVAILABLE_LIVE = ["DEW_POINT_TEMPERATURE", "SOLAR_RADIATION", "SNOWFALL"]  # in the CSVs and the API schema, never in the models


# ── Data Loading ────────────────────────────────────────────────────────────

def load_data(path: str) -> pd.DataFrame:
    """Load a city dataset from a CSV file on disk.

    The CSV must use Seoul schema column names, or be pre-normalised by
    data/prepare_city_data.py before being passed here.
    """
    return pd.read_csv(path)                                 # read CSV; returns DataFrame with all columns intact


# ── Feature Engineering ─────────────────────────────────────────────────────

def create_features(df: pd.DataFrame) -> pd.DataFrame:
    """Derive temporal features from the DATE column.

    Adds year, month, day, dayofweek in-place on a copy of the input DataFrame.
    Does not drop the DATE column — callers decide when to discard it.
    """
    df = df.copy()                                           # avoid mutating the caller's DataFrame in-place
    df["DATE"] = pd.to_datetime(df["DATE"], dayfirst=True)  # parse DD/MM/YYYY strings to Timestamp objects
    df["year"] = df["DATE"].dt.year                          # extract 4-digit calendar year
    df["month"] = df["DATE"].dt.month                        # extract month-of-year (1=Jan … 12=Dec)
    df["day"] = df["DATE"].dt.day                            # extract day-of-month (1-31)
    df["dayofweek"] = df["DATE"].dt.dayofweek                # extract weekday index (Monday=0 … Sunday=6)
    return df                                                # return df with four new temporal columns appended


# ── Feature / Target Split ──────────────────────────────────────────────────

def get_feature_target(df: pd.DataFrame):
    """Separate the feature matrix X from the target vector y.

    Returns:
        X: DataFrame of one-hot-encoded features (DATE, target and NOT_AVAILABLE_LIVE dropped)
        y: Series of RENTED_BIKE_COUNT values

    The X column list must be persisted at training time and re-applied at
    inference time to prevent train/serve schema skew.
    """
    target = "RENTED_BIKE_COUNT"                             # target column name expected in every city dataset
    X = df.drop(columns=[target, "DATE"])                    # drop target and raw date string from feature matrix
    X = X.drop(columns=NOT_AVAILABLE_LIVE, errors="ignore")  # train only on inputs the live forecast can supply
    y = df[target]                                           # isolate hourly demand count as the target Series
    X = pd.get_dummies(X)                                    # one-hot encode all remaining categorical columns
    return X, y                                              # return (feature matrix DataFrame, target Series)


# ── Chronological Train / Test Split ────────────────────────────────────────

def chronological_split(df: pd.DataFrame, train_fraction: float = 0.80):
    """Sort rows by time, then hold out the newest rows for testing.

    `df` must come from create_features (DATE already parsed). The city CSVs are
    not guaranteed to be in time order: until v4.5.2, five of the six were stored
    in DD/MM/YYYY text order, so "the last 20% of rows" was days 25–31 of every
    month rather than the newest period. Sorting here, in the one function every
    caller uses, makes the hold-out a true future period.

    Returns:
        X_train, X_test, y_train, y_test
    """
    df = df.sort_values(["DATE", "HOUR"], kind="stable")    # true time order: date first, then hour of day
    X, y = get_feature_target(df)                            # one-hot encode after sorting; column set is order-independent
    split_idx = int(len(X) * train_fraction)                 # boundary between older (train) and newer (test) rows
    return (X.iloc[:split_idx], X.iloc[split_idx:],          # older rows train, newest rows test
            y.iloc[:split_idx], y.iloc[split_idx:])          # targets aligned with the same rows
