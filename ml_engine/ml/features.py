import numpy as np
import pandas as pd


FEATURE_COLUMNS = [
    "value",
    "hour_sin",
    "hour_cos",
    "month_sin",
    "month_cos",
]


def add_time_features(df, timestamp_col="timestamp"):
    df[timestamp_col] = pd.to_datetime(df[timestamp_col])

    df["hour"] = df[timestamp_col].dt.hour
    df["month"] = df[timestamp_col].dt.month

    df["hour_sin"] = np.sin(2 * np.pi * df["hour"] / 24)
    df["hour_cos"] = np.cos(2 * np.pi * df["hour"] / 24)

    df["month_sin"] = np.sin(2 * np.pi * df["month"] / 12)
    df["month_cos"] = np.cos(2 * np.pi * df["month"] / 12)

    return df


def build_single_prediction_features(value, timestamp):
    timestamp = pd.to_datetime(timestamp)

    hour = timestamp.hour
    month = timestamp.month

    data = {
        "value": [value],
        "hour_sin": [np.sin(2 * np.pi * hour / 24)],
        "hour_cos": [np.cos(2 * np.pi * hour / 24)],
        "month_sin": [np.sin(2 * np.pi * month / 12)],
        "month_cos": [np.cos(2 * np.pi * month / 12)],
    }

    return pd.DataFrame(data, columns=FEATURE_COLUMNS)