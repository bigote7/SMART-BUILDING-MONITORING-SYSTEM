# ml_engine/trust_metrics.py
"""Métriques d'acceptation axe 1 — alertes métier évitées via Trust gate."""
from __future__ import annotations

from datetime import timedelta

from django.db.models import Count, Q
from django.utils import timezone

from sensors.models import Sensor

from .models import SensorTrustResult
from .trust_rules import TRUST_CORE_TYPES


def get_alerts_avoidance_metrics(hours=24, building_id=None, building_ids=None):
    """
    Proportion d'évaluations Trust où les agents ont été bloqués
    (donnée non fiable) sur la fenêtre.

    - total_scored : SensorTrustResult créés sur la période
    - skipped : agents_skipped=True
    - avoided_pct : 100 * skipped / total_scored
    """
    since = timezone.now() - timedelta(hours=hours)
    qs = SensorTrustResult.objects.filter(created_at__gte=since).select_related(
        "sensor_data__sensor__room__floor__building"
    )
    if building_id is not None:
        qs = qs.filter(
            sensor_data__sensor__room__floor__building_id=building_id
        )
    elif building_ids is not None:
        qs = qs.filter(
            sensor_data__sensor__room__floor__building_id__in=building_ids
        )

    total = qs.count()
    skipped = qs.filter(agents_skipped=True).count()
    avoided_pct = round(100.0 * skipped / total, 1) if total else 0.0

    by_type = {}
    for row in (
        qs.values("sensor_data__sensor__sensor_type")
        .annotate(
            total=Count("id"),
            skipped=Count("id", filter=Q(agents_skipped=True)),
        )
        .order_by()
    ):
        st = row["sensor_data__sensor__sensor_type"] or "?"
        t = row["total"]
        s = row["skipped"]
        by_type[st] = {
            "total": t,
            "skipped": s,
            "avoided_pct": round(100.0 * s / t, 1) if t else 0.0,
        }

    # Couverture types heart (T/H/CO2) : capteurs scorés / capteurs existants
    sensors = Sensor.objects.filter(sensor_type__in=TRUST_CORE_TYPES)
    if building_id is not None:
        sensors = sensors.filter(room__floor__building_id=building_id)
    elif building_ids is not None:
        sensors = sensors.filter(room__floor__building_id__in=building_ids)

    core_total = sensors.count()
    core_scored = sensors.filter(trust_snapshot__isnull=False).count()
    core_coverage_pct = (
        round(100.0 * core_scored / core_total, 1) if core_total else 0.0
    )

    return {
        "hours": hours,
        "total_scored": total,
        "alerts_avoided": skipped,
        "avoided_pct": avoided_pct,
        "by_type": by_type,
        "core_types": list(TRUST_CORE_TYPES),
        "core_sensors_total": core_total,
        "core_sensors_scored": core_scored,
        "core_coverage_pct": core_coverage_pct,
        "formula": "avoided_pct = 100 * agents_skipped / trust_results (fenêtre)",
    }
