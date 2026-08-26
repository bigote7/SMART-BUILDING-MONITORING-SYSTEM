import os
import joblib
import pandas as pd

from django.conf import settings
from django.utils import timezone

from sklearn.preprocessing import StandardScaler
from sklearn.svm import OneClassSVM

from sensors.models import Sensor, SensorData
from ml_engine.models import MLModelRegistry
from ml_engine.ml.features import add_time_features, FEATURE_COLUMNS

import numpy as np

from sklearn.linear_model import LinearRegression

from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score

from sensors.models import Sensor
from ml_engine.models import MLForecastModelRegistry
from ml_engine.ml.features import (
    FORECAST_SENSOR_TYPES,
    FORECAST_HORIZON_SECONDS,
    build_room_forecast_timeseries,
    make_forecast_supervised_dataset,
)

ML_SENSOR_TYPES = ["temperature", "humidity", "co2"]

MIN_POINTS = 500
TRAINING_DAYS = 30


def train_model_for_sensor(sensor):
    start_date = timezone.now() - timezone.timedelta(days=TRAINING_DAYS)

    qs = (
        SensorData.objects
        .filter(sensor=sensor, timestamp__gte=start_date)
        .order_by("timestamp")
        .values("timestamp", "normalized_value")
    )

    df = pd.DataFrame(list(qs))

    if df.empty:
        print(f"[SKIP] {sensor.sensor_code}: aucune donnée")
        return None

    if len(df) < MIN_POINTS:
        print(
            f"[SKIP] {sensor.sensor_code}: pas assez de données "
            f"({len(df)} / {MIN_POINTS})"
        )
        return None

    df = df.rename(columns={"normalized_value": "value"})

    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna(subset=["value", "timestamp"])

    df = add_time_features(df, timestamp_col="timestamp")

    X = df[FEATURE_COLUMNS].dropna()

    if len(X) < MIN_POINTS:
        print(
            f"[SKIP] {sensor.sensor_code}: données propres insuffisantes "
            f"({len(X)} / {MIN_POINTS})"
        )
        return None

    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X)

    model = OneClassSVM(
        kernel="rbf",
        nu=0.03,
        gamma=0.05
    )

    model.fit(X_scaled)

    base_dir = os.path.join(
        settings.BASE_DIR,
        "ml_engine",
        "saved_models",
        "sensors"
    )

    os.makedirs(base_dir, exist_ok=True)

    timestamp_str = timezone.now().strftime("%Y%m%d_%H%M%S")
    safe_code = sensor.sensor_code.replace("/", "_").replace("\\", "_")

    model_filename = f"sensor_{sensor.id}_{safe_code}_{timestamp_str}_svm.pkl"
    scaler_filename = f"sensor_{sensor.id}_{safe_code}_{timestamp_str}_scaler.pkl"

    model_path = os.path.join(base_dir, model_filename)
    scaler_path = os.path.join(base_dir, scaler_filename)

    joblib.dump(model, model_path)
    joblib.dump(scaler, scaler_path)

    MLModelRegistry.objects.filter(
        sensor=sensor,
        is_active=True
    ).update(is_active=False)

    registry = MLModelRegistry.objects.create(
        sensor=sensor,
        model_name="OneClassSVM",
        model_path=model_path,
        scaler_path=scaler_path,
        data_points=len(X),
        is_active=True,
        notes=f"Training on last {TRAINING_DAYS} days"
    )

    print(f"[OK] {sensor.sensor_code}: modèle entraîné avec {len(X)} points")

    return registry


def train_all_sensor_models():
    sensors = Sensor.objects.filter(
        sensor_type__in=ML_SENSOR_TYPES,
        status="active"
    )

    print(f"Nombre de capteurs ML trouvés : {sensors.count()}")

    trained_count = 0

    for sensor in sensors:
        registry = train_model_for_sensor(sensor)
        if registry is not None:
            trained_count += 1

    print(f"Nombre de modèles entraînés : {trained_count}")

    return trained_count


# ==========================================================
# FORECASTING TRAINING - Linear Regression
# ==========================================================

FORECAST_TRAINING_DAYS = 7
# ~2h de série 5s après lags/horizon ; seed 7j interpolé en donne largement plus
FORECAST_MIN_POINTS = 500


def train_forecast_model_for_sensor(sensor):
    """
    Entraîne un modèle Linear Regression pour un capteur :
    temperature, humidity ou co2.
    """

    target_sensor_type = sensor.sensor_type

    if target_sensor_type not in FORECAST_SENSOR_TYPES:
        return None

    room = sensor.room

    print(
        f"[FORECAST TRAINING] Start {sensor.sensor_code} "
        f"({target_sensor_type})"
    )

    df = build_room_forecast_timeseries(
        room=room,
        days=FORECAST_TRAINING_DAYS
    )
    print(f"[FORECAST DEBUG] df shape for {sensor.sensor_code}: {df.shape}")
    print(f"[FORECAST DEBUG] df columns for {sensor.sensor_code}: {list(df.columns)}")

    if not df.empty:
        print(f"[FORECAST DEBUG] df start: {df.index.min()}")
        print(f"[FORECAST DEBUG] df end: {df.index.max()}")

    if df.empty:
        print(f"[FORECAST SKIP] Room {room.id}: aucune donnée")
        return None

    X, y, feature_columns = make_forecast_supervised_dataset(
        df=df,
        target_sensor_type=target_sensor_type
    )
    if X is None or y is None:
        print(f"[FORECAST DEBUG] X/y is None for {sensor.sensor_code}")
        print(f"[FORECAST DEBUG] target = {target_sensor_type}")
        print(f"[FORECAST DEBUG] available columns = {list(df.columns)}")

    if X is None or y is None:
        print(f"[FORECAST SKIP] Dataset impossible pour {sensor.sensor_code}")
        return None

    if len(X) < FORECAST_MIN_POINTS:
        print(
            f"[FORECAST SKIP] {sensor.sensor_code}: données insuffisantes "
            f"({len(X)} / {FORECAST_MIN_POINTS})"
        )
        return None

    train_size = int(len(X) * 0.7)

    X_train = X.iloc[:train_size]
    X_test = X.iloc[train_size:]

    y_train = y.iloc[:train_size]
    y_test = y.iloc[train_size:]

    scaler = StandardScaler()

    X_train_scaled = scaler.fit_transform(X_train)
    X_test_scaled = scaler.transform(X_test)

    model = LinearRegression()
    model.fit(X_train_scaled, y_train)

    y_pred = model.predict(X_test_scaled)

    mae = mean_absolute_error(y_test, y_pred)
    rmse = np.sqrt(mean_squared_error(y_test, y_pred))
    r2 = r2_score(y_test, y_pred)

    base_dir = os.path.join(
        settings.BASE_DIR,
        "ml_engine",
        "saved_models",
        "forecasting"
    )

    os.makedirs(base_dir, exist_ok=True)

    safe_code = sensor.sensor_code.replace("/", "_").replace("\\", "_")

    model_filename = f"forecast_{sensor.id}_{safe_code}_{target_sensor_type}_lr.pkl"
    scaler_filename = f"forecast_{sensor.id}_{safe_code}_{target_sensor_type}_scaler.pkl"

    model_path = os.path.join(base_dir, model_filename)
    scaler_path = os.path.join(base_dir, scaler_filename)

    joblib.dump(model, model_path)
    joblib.dump(scaler, scaler_path)

    MLForecastModelRegistry.objects.filter(
        sensor=sensor,
        target_sensor_type=target_sensor_type,
        is_active=True
    ).update(is_active=False)

    registry = MLForecastModelRegistry.objects.create(
        sensor=sensor,
        target_sensor_type=target_sensor_type,
        model_name="Linear Regression",
        model_path=model_path,
        scaler_path=scaler_path,
        feature_columns=feature_columns,
        horizon_seconds=FORECAST_HORIZON_SECONDS,
        resample_seconds=5,
        mae=mae,
        rmse=rmse,
        r2=r2,
        data_points=len(X),
        is_active=True,
        notes=(
            f"Forecasting +1h | Training on last "
            f"{FORECAST_TRAINING_DAYS} days | features={feature_columns}"
        )
    )

    print(
        f"[FORECAST OK] {sensor.sensor_code} | "
        f"MAE={mae:.4f}, RMSE={rmse:.4f}, R2={r2:.4f}"
    )

    return registry


def train_all_forecasting_models():
    """
    Entraîne Linear Regression pour tous les capteurs actifs :
    temperature, humidity, co2.
    """

    sensors = Sensor.objects.filter(
        sensor_type__in=FORECAST_SENSOR_TYPES,
        status="active"
    )

    print(f"[FORECAST] Nombre de capteurs trouvés : {sensors.count()}")

    trained_count = 0

    for sensor in sensors:
        try:
            registry = train_forecast_model_for_sensor(sensor)

            if registry is not None:
                trained_count += 1

        except Exception as e:
            print(f"[FORECAST ERROR] {sensor.sensor_code}: {e}")

    print(f"[FORECAST] Modèles entraînés : {trained_count}")

    return trained_count