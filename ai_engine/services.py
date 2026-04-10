from .agents import ComfortAgent, AirQualityAgent, EnergyAgent, SecurityAgent
from .ml_models import SimpleAnomalyDetector

from sensors.models import SensorData
from alerts.models import Alert

from datetime import datetime


def run_agents_for_room(room,sensor):

    # récupérer dernières valeurs
    data = SensorData.objects.filter(sensor__room=room).order_by("-timestamp")[:50]

    temp = None
    humidity = None
    co2 = None
    motion = None

    temp_values = []

    for d in data:
        if d.sensor.sensor_type == "temperature":
            temp = d.value
            temp_values.append(d.value)

        elif d.sensor.sensor_type == "humidity":
            humidity = d.value

        elif d.sensor.sensor_type == "co2":
            co2 = d.value

        elif d.sensor.sensor_type == "motion":
            motion = d.value

    results = []

    # agents
    results.append(ComfortAgent().evaluate(temp, humidity))
    results.append(AirQualityAgent().evaluate(co2))
    results.append(EnergyAgent().evaluate(motion, temp))

    hour = datetime.now().hour
    results.append(SecurityAgent().evaluate(motion, hour))

    # ML anomaly
    anomaly_detector = SimpleAnomalyDetector()
    if anomaly_detector.detect_temperature(temp_values):
        results.append({
            "agent": "ml",
            "level": "high",
            "message": "Anomalie détectée sur la température"
        })

    # filtrer None
    results = [r for r in results if r]

    # créer alertes
    for r in results:
        Alert.objects.create(
            sensor=sensor,
            message=r["message"],
            severity=r["level"]
        )

    return results