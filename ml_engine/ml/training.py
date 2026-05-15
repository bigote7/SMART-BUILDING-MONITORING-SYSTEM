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