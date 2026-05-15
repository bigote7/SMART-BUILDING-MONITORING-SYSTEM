import joblib

from ml_engine.models import MLModelRegistry
from ml_engine.ml.features import build_single_prediction_features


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