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


# ==========================================================
# FORECASTING FEATURES - Linear Regression
# ==========================================================

from django.utils import timezone

from sensors.models import Sensor, SensorData


FORECAST_SENSOR_TYPES = ["temperature", "humidity", "co2"]

FORECAST_CONTEXT_SENSOR_TYPES = [
    "temperature",
    "humidity",
    "co2",
    "motion",
]

FORECAST_RESAMPLE_FREQ = "5s"

FORECAST_HORIZON_SECONDS = 3600
FORECAST_HORIZON_STEPS = 720

FORECAST_LAG_STEPS = [12, 60, 180, 360, 720]
# 3600 secondes / 5 secondes = 720 lignes


# 12  = 1 min
# 60  = 5 min
# 180 = 15 min
# 360 = 30 min
# 720 = 1h


def get_forecast_feature_columns(target_sensor_type):
    """
    Features utilisées pour le forecasting +1h.

    temperature -> temperature + humidity + lags temperature
    humidity    -> humidity + temperature + lags humidity
    co2         -> co2 + motion + lags co2
    """

    if target_sensor_type == "temperature":
        return [
            "temperature",
            "humidity",
            "temperature_lag_12",
            "temperature_lag_60",
            "temperature_lag_180",
            "temperature_lag_360",
            "temperature_lag_720",
        ]

    if target_sensor_type == "humidity":
        return [
            "humidity",
            "temperature",
            "humidity_lag_12",
            "humidity_lag_60",
            "humidity_lag_180",
            "humidity_lag_360",
            "humidity_lag_720",
        ]

    if target_sensor_type == "co2":
        return [
            "co2",
            "motion",
            "co2_lag_12",
            "co2_lag_60",
            "co2_lag_180",
            "co2_lag_360",
            "co2_lag_720",
        ]

    raise ValueError(f"Unsupported forecast target: {target_sensor_type}")


def build_room_forecast_timeseries(room, days=7):
    """
    Construit un DataFrame temporel pour une room.

    Colonnes possibles :
    temperature, humidity, co2, motion

    Régularisation à 5s (live) ; les séries plus espacées (seed 10 min)
    sont interpolées pour garder les lags / horizon en temps réel.
    """

    since = timezone.now() - timezone.timedelta(days=days)

    sensors = Sensor.objects.filter(
        room=room,
        sensor_type__in=FORECAST_CONTEXT_SENSOR_TYPES
    )

    rows = list(
        SensorData.objects.filter(sensor__in=sensors, timestamp__gte=since)
        .exclude(normalized_value__isnull=True)
        .order_by("timestamp")
        .values("timestamp", "normalized_value", "sensor__sensor_type")
    )

    if not rows:
        return pd.DataFrame()

    df_raw = pd.DataFrame(rows)
    df_raw = df_raw.rename(
        columns={
            "normalized_value": "value",
            "sensor__sensor_type": "sensor_type",
        }
    )
    df_raw["timestamp"] = pd.to_datetime(df_raw["timestamp"], utc=True)
    df_raw["value"] = df_raw["value"].astype(float)
    df_raw = df_raw.sort_values("timestamp")

    df = df_raw.pivot_table(
        index="timestamp",
        columns="sensor_type",
        values="value",
        aggfunc="mean",
    )

    df = df.sort_index()

    # Régularisation à 5 secondes (+ interpolation pour seed 10 min)
    df = df.resample(FORECAST_RESAMPLE_FREQ).mean()

    # Variables continues
    for col in ["temperature", "humidity", "co2"]:
        if col in df.columns:
            df[col] = df[col].interpolate(method="time").ffill().bfill()

    # Motion est binaire : on ne fait pas interpolation linéaire
    if "motion" in df.columns:
        df["motion"] = df["motion"].ffill().fillna(0)
        df["motion"] = df["motion"].round().clip(0, 1)
    else:
        df["motion"] = 0

    return df


def add_forecast_lags(df, target_col):
    """
    Ajoute les lags de la variable cible.
    """

    df = df.copy()

    for lag in FORECAST_LAG_STEPS:
        df[f"{target_col}_lag_{lag}"] = df[target_col].shift(lag)

    return df


def make_forecast_supervised_dataset(df, target_sensor_type):
    """
    Crée X et y pour entraîner Linear Regression.

    y = target_sensor_type à t + 1h
    """

    if df.empty:
        return None, None, None

    if target_sensor_type not in df.columns:
        return None, None, None

    df = add_forecast_lags(df, target_sensor_type)

    future_col = f"{target_sensor_type}_future"
    df[future_col] = df[target_sensor_type].shift(-FORECAST_HORIZON_STEPS)

    feature_columns = get_forecast_feature_columns(target_sensor_type)
    required_columns = feature_columns + [future_col]

    for col in required_columns:
        if col not in df.columns:
            return None, None, None

    df_model = df[required_columns].dropna()

    if df_model.empty:
        return None, None, None

    X = df_model[feature_columns]
    y = df_model[future_col]

    return X, y, feature_columns