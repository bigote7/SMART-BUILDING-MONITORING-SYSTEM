"""
Ticks live démo : injecte une mesure fraîche par capteur actif.

Complète MQTT quand les simulateurs ne tournent pas (salles 102/201/202, etc.).
Si une mesure récente existe déjà (< max_age), le capteur est ignoré.
"""
from __future__ import annotations

import logging
import random
from datetime import timedelta

from django.utils import timezone

from sensors.models import Sensor, SensorData

logger = logging.getLogger(__name__)

UNITS = {
    "temperature": "C",
    "humidity": "%",
    "co2": "ppm",
    "motion": "state",
    "light": "lux",
    "smoke": "ppm",
    "water_flow": "L/min",
}

# Ne pas écraser un flux MQTT déjà frais
DEFAULT_MAX_AGE_SECONDS = 90
# Évite de relancer un tick à chaque requête HTTP opérateur
DEFAULT_HTTP_THROTTLE_SECONDS = 75
CACHE_KEY = "operator_live_tick_last_run"


def _clamp(value: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, value))


def _next_value(sensor: Sensor, last: SensorData | None, now) -> float:
    st = sensor.sensor_type
    prev = float(last.normalized_value) if last is not None else None
    h = now.hour + now.minute / 60.0
    weekday = now.weekday()
    occupied = weekday < 5 and 8.5 <= h < 18.5

    if st == "temperature":
        base = 22.5 if occupied else 20.5
        if prev is None:
            return round(base + random.uniform(-0.4, 0.4), 2)
        return round(_clamp(prev + random.uniform(-0.25, 0.35), 18.0, 28.5), 2)

    if st == "humidity":
        base = 48.0 if occupied else 42.0
        if prev is None:
            return round(base + random.uniform(-2, 2), 2)
        return round(_clamp(prev + random.uniform(-1.2, 1.2), 25.0, 75.0), 2)

    if st == "co2":
        base = 750.0 if occupied else 480.0
        if prev is None:
            return round(base + random.uniform(-40, 40), 1)
        return round(_clamp(prev + random.uniform(-35, 45), 400.0, 1400.0), 1)

    if st == "motion":
        if occupied:
            return 1.0 if random.random() > 0.22 else 0.0
        return 1.0 if random.random() > 0.92 else 0.0

    if st == "light":
        base = 420.0 if (occupied and 8 <= h < 19) else 40.0
        if prev is None:
            return round(base + random.uniform(-30, 30), 1)
        return round(_clamp(prev + random.uniform(-40, 40), 5.0, 900.0), 1)

    if st == "smoke":
        return 0.0

    if st == "water_flow":
        return round(random.uniform(0.0, 0.4) if occupied else 0.0, 3)

    if prev is None:
        return 0.0
    return round(prev + random.uniform(-0.1, 0.1), 3)


def tick_live_sensors(max_age_seconds: int = DEFAULT_MAX_AGE_SECONDS) -> dict:
    """
    Crée une SensorData « maintenant » pour chaque capteur actif
    dont la dernière mesure est trop ancienne.
    """
    now = timezone.now()
    cutoff = now - timedelta(seconds=max(15, int(max_age_seconds)))
    stats = {"sensors": 0, "created": 0, "skipped_fresh": 0}

    sensors = Sensor.objects.filter(status="active").select_related("room")
    for sensor in sensors.iterator():
        stats["sensors"] += 1
        last = (
            SensorData.objects.filter(sensor=sensor)
            .order_by("-timestamp", "-id")
            .first()
        )
        if last is not None and last.timestamp >= cutoff:
            stats["skipped_fresh"] += 1
            continue

        value = _next_value(sensor, last, now)
        unit = UNITS.get(sensor.sensor_type, "")
        SensorData.objects.create(
            sensor=sensor,
            raw_value=str(value),
            raw_unit=unit,
            normalized_value=float(value),
            normalized_unit=unit,
            is_imputed=False,
            timestamp=now,
        )
        stats["created"] += 1

    logger.info("tick_live_sensors: %s", stats)
    return stats


def maybe_refresh_live_data(
    *,
    force: bool = False,
    max_age_seconds: int = DEFAULT_MAX_AGE_SECONDS,
    throttle_seconds: int = DEFAULT_HTTP_THROTTLE_SECONDS,
    refresh_trust: bool = True,
) -> dict:
    """
    Secours HTTP quand Celery Beat n'est pas lancé.

    - Sans force : throttle cache (~75 s) pour ne pas ralentir chaque page.
    - Avec force : tick immédiat (bouton « Rafraîchir données »).
    - Si des mesures sont créées (ou force), recalcule aussi le Trust Score
      pour que l'UI ne reste pas bloquée sur « désynchronisation ».
    """
    from django.core.cache import cache

    result = {
        "ran": False,
        "throttled": False,
        "tick": None,
        "trust": None,
    }

    if not force:
        if cache.get(CACHE_KEY):
            result["throttled"] = True
            return result

    tick_stats = tick_live_sensors(max_age_seconds=max_age_seconds)
    result["ran"] = True
    result["tick"] = tick_stats

    # Marque le throttle même si 0 créée (évite de rescanner trop souvent)
    cache.set(CACHE_KEY, timezone.now().isoformat(), timeout=max(30, int(throttle_seconds)))

    if refresh_trust and (force or tick_stats.get("created", 0) > 0):
        try:
            from ml_engine.trust_service import refresh_trust_for_all_sensors

            result["trust"] = refresh_trust_for_all_sensors()
        except Exception:
            logger.exception("maybe_refresh_live_data: refresh Trust échoué")
            result["trust"] = {"status": "error"}

    return result
