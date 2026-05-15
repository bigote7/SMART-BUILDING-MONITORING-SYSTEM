# ai_engine/agents.py
from django.utils import timezone
from datetime import timedelta
from datetime import datetime

from .rules import (
    TEMP_MAX, TEMP_MIN,
    HUMIDITY_MIN, HUMIDITY_MAX,
    CO2_MAX,
    NIGHT_START_HOUR, NIGHT_END_HOUR,
    LIGHT_MIN, LIGHT_MAX,
    WATER_FLOW_MAX, WATER_LEAK_THRESHOLD,
    NO_MOTION_THRESHOLD, TEMP_ENERGY_THRESHOLD
)


# =========================
# Comfort Agent
# =========================
class ComfortAgent:
    def evaluate(self, sensor, value):
        if sensor.sensor_type == "temperature":
            if value > TEMP_MAX:
                return {
                    "agent": "ComfortAgent",
                    "severity": "medium",
                    "message": f"Température élevée : {value}°C",
                    "sensor": sensor
                }

            if value < TEMP_MIN:
                return {
                    "agent": "ComfortAgent",
                    "severity": "medium",
                    "message": f"Température basse : {value}°C",
                    "sensor": sensor
                }

        if sensor.sensor_type == "humidity":
            if value > HUMIDITY_MAX:
                return {
                    "agent": "ComfortAgent",
                    "severity": "medium",
                    "message": f"Humidité élevée : {value}%",
                    "sensor": sensor
                }

            if value < HUMIDITY_MIN:
                return {
                    "agent": "ComfortAgent",
                    "severity": "low",
                    "message": f"Humidité faible : {value}%",
                    "sensor": sensor
                }

        return None


# =========================
# Air Quality Agent
# =========================
class AirQualityAgent:
    def evaluate(self, sensor, value):
        if sensor.sensor_type != "co2":
            return None

        if value > CO2_MAX:
            return {
                "agent": "AirQualityAgent",
                "severity": "high",
                "message": f"CO2 élevé : {value} ppm",
                "sensor": sensor
            }

        return None


# =========================
# Security Agent
# =========================
class SecurityAgent:
    def evaluate(self, sensor, value):
        if sensor.sensor_type != "motion":
            return None

        current_hour = datetime.now().hour
        is_night = current_hour >= NIGHT_START_HOUR or current_hour < NIGHT_END_HOUR

        if is_night and int(value) == 1:
            return {
                "agent": "SecurityAgent",
                "severity": "high",
                "message": "Mouvement détecté la nuit",
                "sensor": sensor
            }

        return None


# =========================
# Lighting Agent
# =========================
class LightingAgent:
    def evaluate(self, sensor, value):
        if sensor.sensor_type != "light":
            return None

        if value < LIGHT_MIN:
            return {
                "agent": "LightingAgent",
                "severity": "low",
                "message": f"Luminosité faible : {value} lux",
                "sensor": sensor
            }

        if value > LIGHT_MAX:
            return {
                "agent": "LightingAgent",
                "severity": "medium",
                "message": f"Luminosité trop forte : {value} lux",
                "sensor": sensor
            }

        return None


# =========================
# Water Agent
# =========================
class WaterAgent:
    def evaluate(self, sensor, value):
        if sensor.sensor_type != "water_flow":
            return None

        #  Cas critique immédiat
        if value > WATER_FLOW_MAX:
            return {
                "agent": "WaterAgent",
                "severity": "high",
                "message": f"Débit d'eau très élevé : {value} L/min",
                "sensor": sensor
            }

        #  Fenêtre = 5 minutes
        time_threshold = timezone.now() - timedelta(minutes=5)

        recent_data = sensor.data.filter(
            timestamp__gte=time_threshold
        )

        count_total = recent_data.count()

        # sécurité
        if count_total < 20:  # pas assez de données
            return None

        count_positive = recent_data.filter(
            normalized_value__gt=WATER_LEAK_THRESHOLD
        ).count()

        ratio = count_positive / count_total

        #  logique fuite
        if ratio > 0.8:
            return {
                "agent": "WaterAgent",
                "severity": "medium",
                "message": "Débit d'eau continu sur 5 minutes (fuite possible)",
                "sensor": sensor
            }

        return None


# =========================
# Energy Agent (IMPORTANT)
# =========================
class EnergyAgent:
    def evaluate(self, sensor, value):
        """
        Logique :
        - si aucune présence (motion = 0)
        - ET température élevée
        → gaspillage énergétique (clim active inutilement)
        """

        # on ne traite que les capteurs de mouvement
        if sensor.sensor_type != "motion":
            return None

        # si pas de mouvement
        if int(value) == 0:
            room = sensor.room

            # récupérer dernière température de la pièce
            temp_sensor = room.sensors.filter(sensor_type="temperature").first()

            if not temp_sensor:
                return None

            latest_temp_data = temp_sensor.data.order_by("-timestamp").first()

            if not latest_temp_data:
                return None

            temp_value = latest_temp_data.normalized_value

            # condition gaspillage
            if temp_value > TEMP_ENERGY_THRESHOLD:
                return {
                    "agent": "EnergyAgent",
                    "severity": "medium",
                    "message": f"Gaspillage énergétique : {temp_value}°C sans présence",
                    "sensor": sensor
                }

        return None