"""Occupation contextualisée par pièce — Django (axe 2)."""
from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

from sensors.models import SensorData

from .models import RoomOccupancyProfile
from .occupancy_profile import (
    OCCUPANCY_ABNORMAL_RATE,
    OCCUPANCY_MIN_SAMPLES,
    decide_presence,
    build_density_from_events,
    lists_to_matrices,
    matrix_to_lists,
)

logger = logging.getLogger(__name__)

# historque pour construire le profil
OCCUPANCY_LOOKBACK_DAYS = 28
# temporisation anti-spam (secondes)
SECURITY_ALERT_COOLDOWN_SECONDS = 900  # 15 min


def is_motion_reliable(sensor) -> bool:
    snap = getattr(sensor, "trust_snapshot", None)
    if snap is None:
        # pas encore de trust → on laisse passer (repli ; MQTT gate peut déjà bloquer)
        return True
    return snap.status == "reliable"


def compute_room_profile(room, lookback_days=OCCUPANCY_LOOKBACK_DAYS):
    """Recalcule densités jour×heure à partir des mesures motion réelles."""
    motion = room.sensors.filter(sensor_type="motion", status="active").first()
    if motion is None:
        return None

    since = timezone.now() - timedelta(days=lookback_days)
    qs = (
        SensorData.objects.filter(
            sensor=motion,
            is_imputed=False,
            timestamp__gte=since,
        )
        .order_by("timestamp")
        .values_list("timestamp", "normalized_value")
    )

    weekdays, hours, present = [], [], []
    for ts, val in qs:
        # weekday: Mon=0
        weekdays.append(ts.weekday())
        hours.append(ts.hour)
        present.append(int(float(val)) == 1)

    if not weekdays:
        rates, counts = build_density_from_events([], [], [])
    else:
        rates, counts = build_density_from_events(weekdays, hours, present)

    payload = matrix_to_lists(rates, counts)
    n_obs = len(weekdays)
    obj, _ = RoomOccupancyProfile.objects.update_or_create(
        room=room,
        defaults={
            "rates": payload["rates"],
            "counts": payload["counts"],
            "n_observations": n_obs,
            "lookback_days": lookback_days,
            "motion_sensor": motion,
        },
    )
    return obj


def refresh_all_profiles(lookback_days=OCCUPANCY_LOOKBACK_DAYS):
    from building.models import Room

    done = 0
    for room in Room.objects.all():
        if room.sensors.filter(sensor_type="motion").exists():
            compute_room_profile(room, lookback_days=lookback_days)
            done += 1
    return done


def get_profile_matrices(room):
    prof = RoomOccupancyProfile.objects.filter(room=room).first()
    if prof is None:
        return None, None, 0
    rates, counts = lists_to_matrices({"rates": prof.rates, "counts": prof.counts})
    return rates, counts, prof.n_observations


def has_recent_security_alert(sensor, cooldown_seconds=SECURITY_ALERT_COOLDOWN_SECONDS):
    from alerts.models import Alert

    since = timezone.now() - timedelta(seconds=cooldown_seconds)
    return Alert.objects.filter(
        sensor=sensor,
        category="security",
        status="open",
        created_at__gte=since,
    ).exists()


def evaluate_security_presence(sensor, value, when=None):
    """
    Point d'entrée SecurityAgent.
    Retourne dict alerte compatible agents, ou None.
    """
    when = when or timezone.now()
    if sensor.sensor_type != "motion":
        return None

    reliable = is_motion_reliable(sensor)
    rates, counts, _ = get_profile_matrices(sensor.room)

    decision = decide_presence(
        motion_value=value,
        weekday=when.weekday(),
        hour=when.hour,
        rates=rates,
        counts=counts,
        motion_reliable=reliable,
        min_samples=OCCUPANCY_MIN_SAMPLES,
        abnormal_rate=OCCUPANCY_ABNORMAL_RATE,
        use_profile=True,
    )

    if not decision.abnormal:
        return None

    if has_recent_security_alert(sensor):
        return None  # temporisation

    return {
        "agent": "SecurityAgent",
        "severity": decision.severity,
        "message": decision.message,
        "sensor": sensor,
        "occupancy_mode": decision.mode,
        "expected_rate": decision.expected_rate,
        "sample_count": decision.sample_count,
    }


def room_occupancy_summary(room):
    """Payload léger pour UI."""
    rates, counts, n_obs = get_profile_matrices(room)
    if rates is None:
        return {
            "available": False,
            "n_observations": 0,
            "message": "Pas encore de profil d'occupation",
        }

    # heatmap résumé : top créneaux occupés
    flat = []
    days = ["Lun", "Mar", "Mer", "Jeu", "Ven", "Sam", "Dim"]
    for wd in range(7):
        for h in range(24):
            c = int(counts[wd, h])
            if c > 0:
                flat.append(
                    {
                        "day": days[wd],
                        "hour": h,
                        "rate": round(float(rates[wd, h]), 3),
                        "n": c,
                    }
                )
    flat.sort(key=lambda x: (-x["rate"], -x["n"]))
    return {
        "available": True,
        "n_observations": n_obs,
        "top_slots": flat[:8],
        "min_samples": OCCUPANCY_MIN_SAMPLES,
        "abnormal_rate": OCCUPANCY_ABNORMAL_RATE,
        "heatmap_rates": rates.tolist(),
        "heatmap_counts": counts.tolist(),
    }
