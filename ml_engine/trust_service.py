# ml_engine/trust_service.py
"""
Trust Score V1 — qualité du signal IoT (règles statistiques).

Persistance Django + gate MQTT. V2 (Isolation Forest) est un complément
affichable ; le gate agents reste V1 sauf TRUST_V2_GATE_AGENTS=True.
"""
from __future__ import annotations

import logging
from datetime import timedelta

from django.utils import timezone

from sensors.models import Sensor, SensorData

from .models import SensorTrustResult, SensorTrustSnapshot
from .trust_rules import (
    TRUST_CONTINUOUS_TYPES,
    TRUST_GAP_SOFT_SECONDS,
    TRUST_V2_ENABLED,
    TRUST_V2_GATE_AGENTS,
    TRUST_V2_METHOD,
    TRUST_V2_TYPES,
    TRUST_WINDOW_SIZE,
)
from .trust_scoring import score_to_status, score_window_rules, status_label

logger = logging.getLogger(__name__)

__all__ = [
    "compute_trust_for_sensor_data",
    "compute_trust_v2_for_sensor_data",
    "count_alerts_skipped_due_to_trust",
    "get_sensor_trust_payload",
    "mark_agents_skipped",
    "should_skip_business_agents",
    "persist_trust_result",
    "refresh_trust_for_all_sensors",
    "run_trust_analysis_for_sensor_data",
    "score_to_status",
    "score_window_rules",
    "status_label",
    "fill_gaps_before_new_reading",
]


# réexport imputation pour import unique côté MQTT
from .imputation_service import fill_gaps_before_new_reading  # noqa: E402

_V2_BUNDLES: dict = {}
_V2_LOAD_ATTEMPTED: set = set()


def _get_v2_bundle(sensor_type: str = "temperature"):
    """Charge lazy le modèle Isolation Forest pour un type de capteur."""
    if sensor_type in _V2_LOAD_ATTEMPTED:
        return _V2_BUNDLES.get(sensor_type)
    _V2_LOAD_ATTEMPTED.add(sensor_type)
    if not TRUST_V2_ENABLED:
        return None
    try:
        from .trust_v2 import load_bundle, model_path_for_type

        path = model_path_for_type(sensor_type)
        if not path.exists():
            logger.warning("Trust V2 : modèle absent pour %s (%s)", sensor_type, path)
            return None
        bundle = load_bundle(path)
        _V2_BUNDLES[sensor_type] = bundle
        logger.info("Trust V2 chargé (%s) : %s", sensor_type, path)
        return bundle
    except Exception:
        logger.exception("Trust V2 : échec chargement joblib pour %s", sensor_type)
        return None


def _recent_values(sensor, exclude_id=None, limit=TRUST_WINDOW_SIZE, real_only=True):
    qs = SensorData.objects.filter(sensor=sensor).order_by("-timestamp")
    if real_only:
        qs = qs.filter(is_imputed=False)
    if exclude_id is not None:
        qs = qs.exclude(id=exclude_id)
    rows = list(qs[:limit])
    rows.reverse()
    return rows


def _peer_mean(sensor):
    if sensor.sensor_type not in TRUST_CONTINUOUS_TYPES:
        return None
    peers = Sensor.objects.filter(
        room=sensor.room,
        sensor_type=sensor.sensor_type,
        status="active",
    ).exclude(id=sensor.id)
    if not peers.exists():
        return None
    peer_vals = []
    for peer in peers:
        last = (
            peer.data.filter(is_imputed=False)
            .order_by("-timestamp")
            .first()
        )
        if last is not None:
            peer_vals.append(float(last.normalized_value))
    if not peer_vals:
        return None
    return sum(peer_vals) / len(peer_vals)


def compute_trust_for_sensor_data(sensor_data):
    """Calcule le Trust Score V1 pour une mesure (même logique que le lab)."""
    sensor = sensor_data.sensor
    value = float(sensor_data.normalized_value)
    timestamp = sensor_data.timestamp or timezone.now()

    history = _recent_values(sensor, exclude_id=sensor_data.id)
    hist_values = [float(r.normalized_value) for r in history]
    window_values = hist_values + [value]

    # Désync = silence actuel (now − dernière mesure), pas le trou dû à
    # l'arrêt du simulateur / seed 10 min. Un tick de rattrapage frais
    # ne doit plus retomber à 65 (desync_hard).
    age = (timezone.now() - timestamp).total_seconds()
    if age < TRUST_GAP_SOFT_SECONDS:
        gap_ts = None
    else:
        gap_ts = [timestamp - timedelta(seconds=age), timestamp]

    return score_window_rules(
        window_values,
        timestamps=gap_ts,
        sensor_type=sensor.sensor_type,
        peer_mean=_peer_mean(sensor),
    )


def compute_trust_v2_for_sensor_data(sensor_data):
    """
    Trust V2 (Isolation Forest) si type supporté et modèle disponible.
    Retourne None sinon. N'est pas le gate agents par défaut.
    """
    sensor = sensor_data.sensor
    if sensor.sensor_type not in TRUST_V2_TYPES:
        return None
    bundle = _get_v2_bundle(sensor.sensor_type)
    if bundle is None:
        return None

    from .trust_v2 import WINDOW, score_window_v2

    value = float(sensor_data.normalized_value)
    timestamp = sensor_data.timestamp or timezone.now()
    history = _recent_values(sensor, exclude_id=sensor_data.id, limit=WINDOW - 1)
    hist_values = [float(r.normalized_value) for r in history]
    hist_ts = [r.timestamp for r in history]
    window_values = hist_values + [value]
    window_ts = hist_ts + [timestamp]
    if len(window_values) < WINDOW:
        # pad début avec première valeur
        pad = WINDOW - len(window_values)
        window_values = [window_values[0]] * pad + window_values
        window_ts = [window_ts[0]] * pad + window_ts

    try:
        result = score_window_v2(window_values[-WINDOW:], window_ts[-WINDOW:], bundle)
        return {
            "status": result["status"],
            "score_raw": result["score_raw"],
            "method": result.get("method") or TRUST_V2_METHOD,
            "pred": result.get("pred"),
        }
    except Exception:
        logger.exception("Trust V2 scoring échoué sensor=%s", sensor.sensor_code)
        return None


def persist_trust_result(sensor_data, trust, trust_v2=None):
    """Enregistre le résultat V1 (+ V2 optionnel) lié à SensorData + snapshot."""
    v2_status = trust_v2["status"] if trust_v2 else None
    v2_raw = trust_v2["score_raw"] if trust_v2 else None
    v2_method = (trust_v2.get("method") if trust_v2 else "") or ""

    result, _ = SensorTrustResult.objects.update_or_create(
        sensor_data=sensor_data,
        defaults={
            "trust_score": trust["score"],
            "status": trust["status"],
            "reasons": trust["reasons"],
            "method": trust["method"],
            "agents_skipped": False,
            "v2_status": v2_status,
            "v2_score_raw": v2_raw,
        },
    )

    SensorTrustSnapshot.objects.update_or_create(
        sensor=sensor_data.sensor,
        defaults={
            "trust_score": trust["score"],
            "status": trust["status"],
            "reasons": trust["reasons"],
            "method": trust["method"],
            "last_sensor_data": sensor_data,
            "v2_status": v2_status,
            "v2_score_raw": v2_raw,
            "v2_method": v2_method,
        },
    )
    return result


def should_skip_business_agents(trust):
    """Skip énergie / occupation seulement si plus de données (offline)."""
    if not trust:
        return False
    return (trust.get("status") or "") == "offline"


def mark_agents_skipped(trust_result):
    if trust_result is None:
        return
    trust_result.agents_skipped = True
    trust_result.save(update_fields=["agents_skipped"])


def run_trust_analysis_for_sensor_data(sensor_data):
    """Point d'entrée pipeline MQTT : V1 + V2 optionnel."""
    trust = compute_trust_for_sensor_data(sensor_data)
    trust_v2 = compute_trust_v2_for_sensor_data(sensor_data)
    result = persist_trust_result(sensor_data, trust, trust_v2=trust_v2)
    # Payload combiné pour le caller (gate agents = V1 sauf config)
    if trust_v2:
        trust = {
            **trust,
            "v2_status": trust_v2["status"],
            "v2_score_raw": trust_v2["score_raw"],
            "v2_method": trust_v2.get("method"),
        }
        if TRUST_V2_GATE_AGENTS:
            # option experimental : gate aussi si V2 suspect
            if trust_v2["status"] != "reliable":
                trust = {
                    **trust,
                    "is_reliable": False,
                    "status": trust["status"]
                    if trust["status"] != "reliable"
                    else "suspect",
                }
    return trust, result


def refresh_trust_for_all_sensors(force: bool = False):
    """
    Recalcule le Trust Score (V1 + V2 optionnel) sur le dernier point
    de chaque capteur actif. Sert le rafraîchissement périodique Celery
    pour les salles sans flux MQTT live.

    force=True : recalcule même si le dernier SensorData n'a pas changé
    (après un changement de seuils).
    """
    stats = {
        "sensors": 0,
        "updated": 0,
        "skipped_no_data": 0,
        "skipped_unchanged": 0,
        "unreliable": 0,
    }
    sensors = Sensor.objects.filter(status="active").select_related("trust_snapshot")
    for sensor in sensors.iterator():
        stats["sensors"] += 1
        last = (
            SensorData.objects.filter(sensor=sensor)
            .order_by("-timestamp", "-id")
            .first()
        )
        if last is None:
            stats["skipped_no_data"] += 1
            continue
        snap = getattr(sensor, "trust_snapshot", None)
        if (
            not force
            and snap is not None
            and snap.last_sensor_data_id == last.id
        ):
            stats["skipped_unchanged"] += 1
            continue
        trust, result = run_trust_analysis_for_sensor_data(last)
        stats["updated"] += 1
        if should_skip_business_agents(trust):
            mark_agents_skipped(result)
            stats["unreliable"] += 1
    logger.info("Trust refresh: %s", stats)
    return stats


def get_sensor_trust_payload(sensor):
    """Payload JSON pour l'UI opérateur."""
    snapshot = SensorTrustSnapshot.objects.filter(sensor=sensor).first()
    if snapshot is None:
        return {
            "trust_available": False,
            "trust_score": None,
            "trust_status": None,
            "trust_status_label": "Non évalué",
            "trust_reasons": [],
            "trust_is_reliable": None,
            "trust_v2_status": None,
            "trust_v2_score_raw": None,
        }

    return {
        "trust_available": True,
        "trust_score": snapshot.trust_score,
        "trust_status": snapshot.status,
        "trust_status_label": status_label(snapshot.status),
        "trust_reasons": snapshot.reasons or [],
        "trust_is_reliable": snapshot.status == "reliable",
        "trust_v2_status": snapshot.v2_status,
        "trust_v2_score_raw": snapshot.v2_score_raw,
        "trust_v2_method": snapshot.v2_method or None,
    }


def count_alerts_skipped_due_to_trust(hours=24):
    since = timezone.now() - timedelta(hours=hours)
    return SensorTrustResult.objects.filter(
        agents_skipped=True,
        created_at__gte=since,
    ).count()
