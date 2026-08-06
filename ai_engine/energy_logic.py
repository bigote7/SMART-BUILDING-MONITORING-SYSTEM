# ai_engine/energy_logic.py
"""Logique énergie partagée (agent + agrégation)."""
from datetime import timedelta

from django.utils import timezone

from alerts.models import Alert

from .rules import (
    ENERGY_ALERT_COOLDOWN_MINUTES,
    NO_MOTION_THRESHOLD,
    TEMP_ENERGY_THRESHOLD,
)


def get_motion_sensor(room):
    return room.sensors.filter(sensor_type="motion").first()


def get_temperature_sensor(room):
    return room.sensors.filter(sensor_type="temperature").first()


def is_room_empty_long_enough(room):
    """True si aucune présence depuis au moins NO_MOTION_THRESHOLD secondes."""
    motion_sensor = get_motion_sensor(room)
    if not motion_sensor:
        return False

    cutoff = timezone.now() - timedelta(seconds=NO_MOTION_THRESHOLD)

    last_presence = (
        motion_sensor.data.filter(normalized_value=1)
        .order_by("-timestamp")
        .first()
    )

    if last_presence is not None:
        return last_presence.timestamp < cutoff

    oldest = motion_sensor.data.order_by("timestamp").first()
    if not oldest:
        return False

    return oldest.timestamp <= cutoff


def get_latest_temperature(room):
    temp_sensor = get_temperature_sensor(room)
    if not temp_sensor:
        return None

    latest = temp_sensor.data.order_by("-timestamp").first()
    if not latest:
        return None

    return latest.normalized_value


def get_empty_for_seconds(room):
    """Secondes depuis la dernière présence (ou None si indéterminé)."""
    motion_sensor = get_motion_sensor(room)
    if not motion_sensor:
        return None

    now = timezone.now()
    last_presence = (
        motion_sensor.data.filter(normalized_value=1)
        .order_by("-timestamp")
        .first()
    )

    if last_presence is not None:
        return max(0, int((now - last_presence.timestamp).total_seconds()))

    oldest = motion_sensor.data.order_by("timestamp").first()
    if not oldest:
        return None

    return max(0, int((now - oldest.timestamp).total_seconds()))


def has_open_energy_alert(room):
    """Anti-spam : une alerte énergie ouverte existe déjà pour la pièce."""
    return Alert.objects.filter(
        sensor__room=room,
        category="energy",
        status="open",
    ).exists()


def has_recent_energy_alert(
    room, cooldown_minutes=ENERGY_ALERT_COOLDOWN_MINUTES, agent_name=None
):
    """
    Anti-spam temporel : une alerte énergie a déjà été émise récemment.

    Complète `has_open_energy_alert` : une fois l'alerte traitée (résolue), on
    évite d'en recréer une immédiatement alors que la pièce n'a pas eu le temps
    de refroidir.
    """
    cutoff = timezone.now() - timedelta(minutes=cooldown_minutes)
    alerts = Alert.objects.filter(
        sensor__room=room,
        category="energy",
        created_at__gte=cutoff,
    )
    if agent_name:
        alerts = alerts.filter(agent_name=agent_name)
    return alerts.exists()


def get_room_alert_sensor(room):
    """Capteur porteur d'une alerte de pièce (température, sinon présence)."""
    return get_temperature_sensor(room) or get_motion_sensor(room)


def should_raise_energy_alert(room, temp_value=None):
    """
    True si la pièce est vide assez longtemps et T > seuil.
    Ne gère pas l'anti-spam (à faire à part).
    """
    if not is_room_empty_long_enough(room):
        return False

    if temp_value is None:
        temp_value = get_latest_temperature(room)

    if temp_value is None or temp_value <= TEMP_ENERGY_THRESHOLD:
        return False

    return True
