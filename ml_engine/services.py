from ml_engine.models import MLAnomalyResult
from ml_engine.ml.inference import detect_sensor_anomaly


ML_SENSOR_TYPES = ["temperature", "humidity", "co2"]


def run_ml_analysis_for_sensor_data(sensor_data):
    sensor = sensor_data.sensor

    if sensor.sensor_type not in ML_SENSOR_TYPES:
        return None

    value = sensor_data.normalized_value
    timestamp = sensor_data.timestamp

    ml_result = detect_sensor_anomaly(
        sensor=sensor,
        value=value,
        timestamp=timestamp
    )

    if not ml_result["available"]:
        print("ML non disponible :", ml_result["reason"])
        return None

    result, created = MLAnomalyResult.objects.update_or_create(
        sensor_data=sensor_data,
        defaults={
            "model": ml_result["model"],
            "is_anomaly": ml_result["is_anomaly"],
            "score": ml_result["score"],
        }
    )

    return result

# ==========================================================
# FORECASTING SERVICE - bouton opérateur
# ==========================================================

from ml_engine.ml.inference import run_forecasting_for_room_by_operator


def run_ml_forecasting_for_room_by_operator(room):
    """
    Service utilisé par la view quand l'opérateur clique sur le bouton.
    """

    try:
        return run_forecasting_for_room_by_operator(room)

    except Exception as e:
        print(f"[FORECAST SERVICE ERROR] {e}")
        return []