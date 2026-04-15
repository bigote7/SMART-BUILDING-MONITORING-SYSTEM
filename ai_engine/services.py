from .agents import ComfortAgent, AirQualityAgent, EnergyAgent, SecurityAgent
from .ml_models import SimpleAnomalyDetector

from sensors.models import SensorData
from alerts.models import Alert

from datetime import datetime


def run_agents_for_room(room, trigger_sensor):
    # récupérer les 50 dernières données de la room
    data = (
        SensorData.objects
        .filter(sensor__room=room)
        .select_related("sensor")
        .order_by("-timestamp")[:50]
    )

    temp = None
    humidity = None
    co2 = None
    motion = None

    temp_values = []

    for d in data:
        sensor_type = d.sensor.sensor_type
        value = d.normalized_value

        # garder seulement la valeur la plus récente de chaque type
        if sensor_type == "temperature":
            if temp is None:
                temp = value
            temp_values.append(value)

        elif sensor_type == "humidity":
            if humidity is None:
                humidity = value

        elif sensor_type == "co2":
            if co2 is None:
                co2 = value

        elif sensor_type == "motion":
            if motion is None:
                motion = value

    results = []

    # agents rule-based
    comfort_result = ComfortAgent().evaluate(temp, humidity)
    if comfort_result:
        results.append(comfort_result)

    air_result = AirQualityAgent().evaluate(co2)
    if air_result:
        results.append(air_result)

    energy_result = EnergyAgent().evaluate(motion, temp)
    if energy_result:
        results.append(energy_result)

    hour = datetime.now().hour
    security_result = SecurityAgent().evaluate(motion, hour)
    if security_result:
        results.append(security_result)

    # ML anomaly
    anomaly_detector = SimpleAnomalyDetector()
    if temp_values and anomaly_detector.detect_temperature(temp_values):
        results.append({
            "agent": "ml",
            "severity": "high",
            "message": "Anomalie détectée sur la température",
            "sensor": trigger_sensor,
        })

    created_alerts = []

    # créer alertes
    for r in results:
        alert_sensor = r.get("sensor") or trigger_sensor
        severity = r.get("severity")
        message = r.get("message")

        if not alert_sensor or not severity or not message:
            continue

        alert = Alert.objects.create(
            sensor=alert_sensor,
            message=message,
            severity=severity
        )
        created_alerts.append(alert)

    return results