import joblib

from ml_engine.models import MLModelRegistry
from ml_engine.ml.features import build_single_prediction_features


from datetime import timedelta

from sensors.models import Sensor, SensorData
from ml_engine.models import MLForecastModelRegistry, MLForecastResult
from ml_engine.ml.features import (
    build_room_forecast_timeseries,
    add_forecast_lags,
)


_model_cache = {}
_scaler_cache = {}


ML_SENSOR_TYPES = ["temperature", "humidity", "co2"]


def get_active_model_for_sensor(sensor):
    return (
        MLModelRegistry.objects
        .filter(sensor=sensor, is_active=True)
        .order_by("-trained_at")
        .first()
    )


def load_model_and_scaler(registry):
    key = registry.id

    if key not in _model_cache:
        _model_cache[key] = joblib.load(registry.model_path)

    if key not in _scaler_cache:
        _scaler_cache[key] = joblib.load(registry.scaler_path)

    return _model_cache[key], _scaler_cache[key]


def detect_sensor_anomaly(sensor, value, timestamp):
    if sensor.sensor_type not in ML_SENSOR_TYPES:
        return {
            "available": False,
            "is_anomaly": False,
            "score": None,
            "model": None,
            "reason": "Ce type de capteur n'est pas concerné par le ML",
        }

    registry = get_active_model_for_sensor(sensor)

    if registry is None:
        return {
            "available": False,
            "is_anomaly": False,
            "score": None,
            "model": None,
            "reason": "Aucun modèle actif pour ce capteur",
        }

    model, scaler = load_model_and_scaler(registry)

    X_new = build_single_prediction_features(
        value=value,
        timestamp=timestamp
    )

    X_scaled = scaler.transform(X_new)

    prediction = model.predict(X_scaled)[0]
    score = model.decision_function(X_scaled)[0]

    return {
        "available": True,
        "is_anomaly": prediction == -1,
        "score": float(score),
        "model": registry,
        "model_id": registry.id,
        "model_name": registry.model_name,
    }

# ==========================================================
# FORECASTING INFERENCE - appelé par bouton opérateur
# ==========================================================


_forecast_model_cache = {}
_forecast_scaler_cache = {}


def get_active_forecast_model_for_sensor(sensor):
    """
    Récupère le dernier modèle forecasting actif du capteur.
    """

    return (
        MLForecastModelRegistry.objects
        .filter(
            sensor=sensor,
            target_sensor_type=sensor.sensor_type,
            is_active=True
        )
        .order_by("-trained_at")
        .first()
    )


def load_forecast_model_and_scaler(registry):
    """
    Charge le modèle Linear Regression et le scaler.
    On utilise un cache pour éviter de recharger les fichiers à chaque clic.
    """

    key = registry.id

    if key not in _forecast_model_cache:
        _forecast_model_cache[key] = joblib.load(registry.model_path)

    if key not in _forecast_scaler_cache:
        _forecast_scaler_cache[key] = joblib.load(registry.scaler_path)

    return _forecast_model_cache[key], _forecast_scaler_cache[key]


def predict_forecast_for_sensor(sensor):
    """
    Prédit la valeur future +1h pour un capteur :
    temperature, humidity ou co2.
    """

    if sensor.sensor_type not in ["temperature", "humidity", "co2"]:
        return {
            "available": False,
            "created": False,
            "reason": "Sensor type not supported for forecasting",
        }

    registry = get_active_forecast_model_for_sensor(sensor)

    if registry is None:
        return {
            "available": False,
            "created": False,
            "sensor_code": sensor.sensor_code,
            "target": sensor.sensor_type,
            "reason": "No active forecasting model",
        }

    room = sensor.room
    target_sensor_type = sensor.sensor_type

    df = build_room_forecast_timeseries(room=room, days=2)

    if df.empty:
        return {
            "available": False,
            "created": False,
            "sensor_code": sensor.sensor_code,
            "target": target_sensor_type,
            "reason": "No recent room data",
        }

    if target_sensor_type not in df.columns:
        return {
            "available": False,
            "created": False,
            "sensor_code": sensor.sensor_code,
            "target": target_sensor_type,
            "reason": f"Missing target column {target_sensor_type}",
        }

    df = add_forecast_lags(df, target_sensor_type)

    feature_columns = registry.feature_columns

    for col in feature_columns:
        if col not in df.columns:
            return {
                "available": False,
                "created": False,
                "sensor_code": sensor.sensor_code,
                "target": target_sensor_type,
                "reason": f"Missing feature {col}",
            }

    X_last = df[feature_columns].dropna().tail(1)

    if X_last.empty:
        return {
            "available": False,
            "created": False,
            "sensor_code": sensor.sensor_code,
            "target": target_sensor_type,
            "reason": "Not enough lag data",
        }

    try:
        model, scaler = load_forecast_model_and_scaler(registry)
    except Exception as e:
        return {
            "available": False,
            "created": False,
            "sensor_code": sensor.sensor_code,
            "target": target_sensor_type,
            "reason": f"Cannot load model/scaler: {e}",
        }

    try:
        X_scaled = scaler.transform(X_last)
        predicted_value = float(model.predict(X_scaled)[0])
    except Exception as e:
        return {
            "available": False,
            "created": False,
            "sensor_code": sensor.sensor_code,
            "target": target_sensor_type,
            "reason": f"Prediction error: {e}",
        }

    last_timestamp = X_last.index[-1]

    prediction_for = last_timestamp + timedelta(
        seconds=registry.horizon_seconds
    )

    last_sensor_data = (
        SensorData.objects
        .filter(sensor=sensor)
        .order_by("-timestamp")
        .first()
    )

    predicted_unit = last_sensor_data.normalized_unit if last_sensor_data else ""

    result = MLForecastResult.objects.create(
        sensor=sensor,
        trigger_sensor_data=None,
        model_registry=registry,
        predicted_value=predicted_value,
        predicted_unit=predicted_unit,
        horizon_seconds=registry.horizon_seconds,
        prediction_for=prediction_for,
    )

    return {
        "available": True,
        "created": True,
        "result_id": result.id,
        "sensor_code": sensor.sensor_code,
        "target": target_sensor_type,
        "predicted_value": predicted_value,
        "predicted_unit": predicted_unit,
        "prediction_for": prediction_for.isoformat(),
    }


def run_forecasting_for_room_by_operator(room):
    """
    Fonction appelée quand l'opérateur clique sur le bouton.
    Elle prédit temperature, humidity et co2 pour la room.
    """

    sensors = Sensor.objects.filter(
        room=room,
        sensor_type__in=["temperature", "humidity", "co2"],
        status="active"
    )

    results = []

    for sensor in sensors:
        result = predict_forecast_for_sensor(sensor)
        results.append(result)

    return results