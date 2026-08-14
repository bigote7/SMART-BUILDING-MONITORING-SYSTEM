# ml_engine/trust_overview.py
"""Agrégation Trust Score pour l'UI opérateur (Fiabilité des capteurs)."""
from django.utils import timezone

from sensors.models import Sensor

from alerts.recommendations import recommend_action

from .trust_metrics import get_alerts_avoidance_metrics
from .trust_rules import TRUST_CORE_TYPES
from .trust_scoring import status_label
from .trust_service import count_alerts_skipped_due_to_trust

REASON_LABELS = {
    "stuck": "Capteur bloqué",
    "high_noise": "Bruit / pics anormaux",
    "desync_soft": "Léger retard de synchro",
    "desync_hard": "Désynchronisation forte",
    "peer_drift": "Écart avec voisins",
    "peer_inconsistency": "Incohérence entre pairs",
    "out_of_range": "Hors plage physique",
    "no_data": "Pas de données",
}

TYPE_LABELS = {
    "temperature": "Température",
    "humidity": "Humidité",
    "co2": "CO₂",
    "smoke": "Fumée",
    "motion": "Mouvement",
    "light": "Luminosité",
    "water_flow": "Débit eau",
}


def reason_labels(reasons):
    return [REASON_LABELS.get(r, r) for r in (reasons or [])]


def get_trust_overview(building_id=None, building_ids=None):
    """KPIs + liste capteurs scorés pour les bâtiments de l'opérateur."""
    sensors = Sensor.objects.select_related(
        "room",
        "room__floor",
        "room__floor__building",
        "trust_snapshot",
    )

    if building_id is not None:
        sensors = sensors.filter(room__floor__building_id=building_id)
    elif building_ids is not None:
        sensors = sensors.filter(room__floor__building_id__in=building_ids)

    sensors = list(sensors.order_by("room__floor__building__name", "sensor_code"))

    rows = []
    counts = {"reliable": 0, "suspect": 0, "offline": 0, "unknown": 0}
    score_sum = 0
    scored_n = 0
    energy_issues = 0
    core_issues = 0
    v2_agree = 0
    v2_n = 0

    for sensor in sensors:
        snap = getattr(sensor, "trust_snapshot", None)
        is_energy = sensor.sensor_type in ("temperature", "motion")
        is_core = sensor.sensor_type in TRUST_CORE_TYPES
        v2_disagree = False

        if snap is None:
            counts["unknown"] += 1
            status = None
            label = "Non évalué"
            score = None
            reasons = []
            updated_at = None
            method = None
            v2_status = None
            v2_raw = None
            v2_method = None
        else:
            status = snap.status
            label = status_label(status)
            score = snap.trust_score
            reasons = reason_labels(snap.reasons)
            updated_at = snap.updated_at
            method = snap.method
            v2_status = getattr(snap, "v2_status", None) or None
            v2_raw = getattr(snap, "v2_score_raw", None)
            v2_method = getattr(snap, "v2_method", None) or None
            if status in counts:
                counts[status] += 1
            else:
                counts["unknown"] += 1
            if score is not None:
                score_sum += score
                scored_n += 1
            if is_energy and status in ("suspect", "offline"):
                energy_issues += 1
            if is_core and status in ("suspect", "offline"):
                core_issues += 1
            if v2_status:
                v2_n += 1
                # map offline V1 to non-reliable for compare
                v1_ok = status == "reliable"
                v2_ok = v2_status == "reliable"
                v2_disagree = v1_ok != v2_ok
                if not v2_disagree:
                    v2_agree += 1

        room = sensor.room
        floor = room.floor
        building = floor.building
        st = status if status in counts else "unknown"
        if st == "offline":
            action_label = "Intervention"
            action_hint = recommend_action(kind="trust", trust_status="offline")
        elif st == "suspect":
            action_label = "Vérifier"
            action_hint = recommend_action(kind="trust", trust_status="suspect")
        elif v2_disagree:
            action_label = "Comparer"
            action_hint = recommend_action(kind="trust_diverge")
        else:
            action_label = "Voir pièce"
            action_hint = recommend_action(kind="trust", trust_status="reliable")

        rows.append(
            {
                "sensor_id": sensor.id,
                "sensor_code": sensor.sensor_code,
                "sensor_type": sensor.sensor_type,
                "sensor_type_label": TYPE_LABELS.get(
                    sensor.sensor_type, sensor.sensor_type
                ),
                "room_id": room.id,
                "room_name": room.name,
                "floor_number": floor.number,
                "floor_label": f"Étage {floor.number}",
                "building_id": building.id,
                "building_name": building.name,
                "trust_score": score,
                "trust_status": st,
                "trust_status_label": label,
                "trust_reasons": reasons,
                "method": method or "—",
                "v2_status": v2_status,
                "v2_status_label": status_label(v2_status) if v2_status else None,
                "v2_score_raw": round(v2_raw, 4) if v2_raw is not None else None,
                "v2_method": v2_method or "—",
                "v2_disagree": v2_disagree,
                "updated_at": updated_at,
                "room_url": f"/dashbord/operator/rooms/{room.id}/",
                "energy_url": f"/building/operator/energy/?building_id={building.id}",
                "is_energy_relevant": is_energy,
                "is_core": is_core,
                "action_label": action_label,
                "action_hint": action_hint,
                "recommendation": action_hint,
                "priority": {"offline": 0, "suspect": 1, "unknown": 2, "reliable": 3}.get(
                    st, 9
                ),
            }
        )

    status_order = {"offline": 0, "suspect": 1, "unknown": 2, "reliable": 3}
    rows.sort(
        key=lambda r: (
            status_order.get(r["trust_status"], 9),
            0 if r["is_core"] else 1,
            0 if r["is_energy_relevant"] else 1,
            r["sensor_code"],
        )
    )

    total = len(rows)
    reliable_pct = round(100 * counts["reliable"] / total) if total else 0
    issue_pct = (
        round(100 * (counts["suspect"] + counts["offline"]) / total) if total else 0
    )
    # Score flotte pondéré : fiable=100, suspect=55, unknown=40, hors service=10.
    health_score = (
        round(
            (
                100 * counts["reliable"]
                + 55 * counts["suspect"]
                + 40 * counts["unknown"]
                + 10 * counts["offline"]
            )
            / total
        )
        if total
        else 100
    )
    bar = {
        "reliable": round(100 * counts["reliable"] / total) if total else 0,
        "suspect": round(100 * counts["suspect"] / total) if total else 0,
        "offline": round(100 * counts["offline"] / total) if total else 0,
        "unknown": round(100 * counts["unknown"] / total) if total else 0,
    }

    avoidance = get_alerts_avoidance_metrics(
        hours=24, building_id=building_id, building_ids=building_ids
    )

    return {
        "kpis": {
            "sensors_total": total,
            "reliable": counts["reliable"],
            "suspect": counts["suspect"],
            "offline": counts["offline"],
            "unknown": counts["unknown"],
            "avg_score": round(score_sum / scored_n) if scored_n else None,
            "health_score": health_score,
            "reliable_pct": reliable_pct,
            "issue_pct": issue_pct,
            "energy_issues": energy_issues,
            "core_issues": core_issues,
            "agents_skipped_24h": count_alerts_skipped_due_to_trust(hours=24)
            if building_id is None and building_ids is None
            else avoidance["alerts_avoided"],
            "alerts_avoided_pct": avoidance["avoided_pct"],
            "alerts_scored_24h": avoidance["total_scored"],
            "core_coverage_pct": avoidance["core_coverage_pct"],
            "core_scored": avoidance["core_sensors_scored"],
            "core_total": avoidance["core_sensors_total"],
            "v2_scored": v2_n,
            "v2_agree_pct": round(100 * v2_agree / v2_n) if v2_n else None,
            "v2_disagree": max(0, v2_n - v2_agree) if v2_n else 0,
            "priority_count": counts["offline"] + counts["suspect"],
            "bar": bar,
        },
        "sensors": rows,
        "priority_sensors": [
            r
            for r in rows
            if r["trust_status"] in ("offline", "suspect") or r.get("v2_disagree")
        ][:6],
        "generated_at": timezone.now(),
        "legend": [
            {"key": "reliable", "label": "Fiable", "hint": "Score ≥ 70 — agents actifs"},
            {
                "key": "suspect",
                "label": "Suspect",
                "hint": "40–69 — agents bloqués",
            },
            {
                "key": "offline",
                "label": "Hors service",
                "hint": "< 40 — signal inutilisable",
            },
            {
                "key": "unknown",
                "label": "Non évalué",
                "hint": "Pas encore de Trust Score",
            },
        ],
    }
