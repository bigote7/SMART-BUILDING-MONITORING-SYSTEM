"""Reconstruction des mesures manquantes — intégration Django / MQTT (1.4).

Les points reconstruits sont persistés avec is_imputed=True et
n'alimentent ni le Trust Score (fenêtre réelle), ni les agents métier.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

from sensors.models import Sensor, SensorData

from .imputation import METHOD_LINEAR, impute
from .trust_rules import TRUST_CONTINUOUS_TYPES, TRUST_GAP_SOFT_SECONDS, TRUST_WINDOW_SIZE

logger = logging.getLogger(__name__)

# Trou minimal pour déclencher une reconstruction (s)
IMPUTATION_GAP_SECONDS = TRUST_GAP_SOFT_SECONDS  # 45
# Espacement cible entre points reconstruits (s)
IMPUTATION_STEP_SECONDS = 15
# Cap anti-explosion si capteur longuement offline
IMPUTATION_MAX_POINTS = 12
# Méthode prod par défaut (référence simple, fiable en temps réel)
IMPUTATION_DEFAULT_METHOD = METHOD_LINEAR
IMPUTATION_HISTORY = max(TRUST_WINDOW_SIZE, 40)


def _last_real_data(sensor, before=None):
    """Dernière mesure réelle (is_imputed=False) avant un point donné."""
    qs = SensorData.objects.filter(sensor=sensor, is_imputed=False)
    if before is not None:
        qs = qs.exclude(pk=before.pk).filter(timestamp__lt=before.timestamp)
    return qs.order_by("-timestamp").first()


def plan_gap_timestamps(
    t_left,
    t_right,
    step_seconds=IMPUTATION_STEP_SECONDS,
    max_points=IMPUTATION_MAX_POINTS,
    min_gap=IMPUTATION_GAP_SECONDS,
):
    """Horodatages strictement entre left et right (vides si gap trop court)."""
    gap = (t_right - t_left).total_seconds()
    if gap < min_gap:
        return []
    n = int(gap // step_seconds) - 1
    if n <= 0:
        n = 1
    n = min(n, max_points)
    return [t_left + timedelta(seconds=gap * (i + 1) / (n + 1)) for i in range(n)]


def reconstruct_gap_values(
    history_values,
    history_ts,
    hole_ts,
    endpoint_value,
    endpoint_ts,
    method=IMPUTATION_DEFAULT_METHOD,
):
    """Reconstruit les valeurs sur hole_ts (historique + NaN + endpoint)."""
    if not hole_ts:
        return []

    values = list(history_values) + [float("nan")] * len(hole_ts) + [float(endpoint_value)]
    timestamps = list(history_ts) + list(hole_ts) + [endpoint_ts]
    try:
        res = impute(
            values,
            timestamps,
            method=method,
            n_neighbors=5,
            n_lags=3,
            n_estimators=60,
        )
    except Exception:
        logger.exception("Imputation %s échouée → fallback linear_time", method)
        res = impute(values, timestamps, method=METHOD_LINEAR)

    start = len(history_values)
    end = start + len(hole_ts)
    return [float(v) for v in res.values[start:end]]


def fill_gaps_before_new_reading(
    sensor_data,
    *,
    method=IMPUTATION_DEFAULT_METHOD,
    dry_run=False,
):
    """
    Après insertion d'une mesure **réelle**, crée les points dans le trou
    (is_imputed=True, imputation_method renseigné).

    Returns:
        list[SensorData] (ou list[dict] si dry_run)
    """
    sensor = sensor_data.sensor
    if getattr(sensor_data, "is_imputed", False):
        return []
    if sensor.sensor_type not in TRUST_CONTINUOUS_TYPES:
        return []

    t_right = sensor_data.timestamp or timezone.now()
    last_real = _last_real_data(sensor, before=sensor_data)
    if last_real is None:
        return []

    t_left = last_real.timestamp
    hole_ts = plan_gap_timestamps(t_left, t_right)
    if not hole_ts:
        return []

    history = list(
        reversed(
            list(
                SensorData.objects.filter(
                    sensor=sensor,
                    is_imputed=False,
                    timestamp__lte=t_left,
                ).order_by("-timestamp")[:IMPUTATION_HISTORY]
            )
        )
    )
    if history:
        hist_values = [float(r.normalized_value) for r in history]
        hist_ts = [r.timestamp for r in history]
    else:
        hist_values = [float(last_real.normalized_value)]
        hist_ts = [t_left]

    filled_vals = reconstruct_gap_values(
        hist_values,
        hist_ts,
        hole_ts,
        float(sensor_data.normalized_value),
        t_right,
        method=method,
    )

    unit = sensor_data.normalized_unit or ""
    saved = []
    for ts, val in zip(hole_ts, filled_vals):
        if dry_run:
            saved.append(
                {
                    "timestamp": ts,
                    "value": float(val),
                    "is_imputed": True,
                    "imputation_method": method,
                }
            )
            continue

        sd = SensorData.objects.create(
            sensor=sensor,
            raw_value=f"imputed:{float(val):.4f}",
            raw_unit=unit,
            normalized_value=float(val),
            normalized_unit=unit,
            is_imputed=True,
            imputation_method=method,
        )
        # auto_now_add force "now" → repositionner dans le trou
        SensorData.objects.filter(pk=sd.pk).update(timestamp=ts)
        sd.timestamp = ts
        saved.append(sd)

    if saved and not dry_run:
        logger.info(
            "Imputation MQTT %s : %d point(s) (%s) entre %s et %s",
            sensor.sensor_code,
            len(saved),
            method,
            t_left,
            t_right,
        )
    return saved
