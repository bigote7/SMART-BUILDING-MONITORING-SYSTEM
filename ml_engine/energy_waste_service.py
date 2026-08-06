"""
Service Django — anticipation du gaspillage énergétique par pièce (axe 3).

Sert le modèle « champion » (GRU séquentiel si disponible, sinon Random Forest
multi-tâches) et applique le filtre Trust : aucune prédiction n'est exposée si
le capteur de température ou de présence de la pièce est suspect ou hors
service, car anticiper sur des mesures non fiables produirait de fausses
alertes.
"""
from __future__ import annotations

import logging

from django.utils import timezone

from sensors.models import SensorData

from .energy_waste import (
    DEFAULT_MODEL_PATH,
    HORIZON_STEPS,
    STEP_MINUTES,
    WINDOW_STEPS,
    load_bundle,
    load_meta,
)
from .trust_service import get_sensor_trust_payload

logger = logging.getLogger(__name__)

_BUNDLE = None
_LOAD_ATTEMPTED = False

# Seuil d'affichage : au-delà, la pièce apparaît en « risque anticipé » même si
# le seuil de décision du modèle n'est pas atteint (vigilance opérateur).
RISK_PROBA_THRESHOLD = 0.45

CHAMPION_LABELS = {
    "persistence": "Persistance (référence)",
    "logistic_regression": "Régression logistique (référence)",
    "random_forest": "Random Forest (référence)",
    "rf_multitask": "Random Forest multi-tâches",
    "gru_multitask": "GRU séquentiel multi-tâches (apprentissage profond)",
}

TRUST_LABELS = {
    "reliable": "Fiable",
    "suspect": "Suspect",
    "offline": "Hors service",
    "unknown": "Inconnu",
}
# Un capteur suspect ou hors service invalide l'anticipation.
TRUST_BLOCKING = ("suspect", "offline")


# ---------------------------------------------------------------------------
# Chargement du champion
# ---------------------------------------------------------------------------
def _load_champion():
    """
    Charge le modèle actif : d'abord le registre en base, sinon les artefacts
    sur disque. Le GRU est préféré lorsque la comparaison le désigne champion.
    """
    meta = load_meta()
    champion = meta.get("champion")

    registry = None
    try:
        from .models import EnergyWasteModelRegistry

        registry = EnergyWasteModelRegistry.objects.filter(is_active=True).first()
        if registry is not None:
            champion = registry.kind
    except Exception:
        logger.debug("Registre énergie indisponible, repli sur les artefacts disque")

    if champion == "gru_multitask":
        try:
            from .energy_waste_dl import DEFAULT_DL_PATH, load_gru_bundle

            if DEFAULT_DL_PATH.exists():
                bundle = load_gru_bundle(DEFAULT_DL_PATH)
                logger.info("Anticipation énergie : champion GRU chargé")
                return bundle, registry
            logger.warning("Champion GRU annoncé mais artefact absent : %s", DEFAULT_DL_PATH)
        except Exception:
            logger.exception("Échec chargement GRU, repli sur Random Forest")

    if not DEFAULT_MODEL_PATH.exists():
        logger.warning("Anticipation énergie : aucun modèle (%s)", DEFAULT_MODEL_PATH)
        return None, registry

    bundle = load_bundle(DEFAULT_MODEL_PATH)
    logger.info("Anticipation énergie : Random Forest multi-tâches chargé")
    return bundle, registry


def get_bundle():
    """Modèle en cache mémoire (chargé une seule fois par processus)."""
    global _BUNDLE, _LOAD_ATTEMPTED
    if _LOAD_ATTEMPTED:
        return _BUNDLE
    _LOAD_ATTEMPTED = True
    try:
        _BUNDLE, _ = _load_champion()
    except Exception:
        logger.exception("Anticipation énergie : échec du chargement")
        _BUNDLE = None
    return _BUNDLE


def reload_bundle():
    """Force le rechargement après un entraînement."""
    global _BUNDLE, _LOAD_ATTEMPTED
    _LOAD_ATTEMPTED = False
    _BUNDLE = None
    return get_bundle()


def get_model_info() -> dict:
    """Métadonnées du modèle servi, pour l'API et le bandeau du dashboard."""
    bundle = get_bundle()
    meta = load_meta()
    comparison = meta.get("comparison") or {}
    champion_key = meta.get("champion")
    champion_metrics = comparison.get(champion_key) or {}

    info = {
        "available": bundle is not None,
        "method": getattr(bundle, "method", None),
        "champion": champion_key,
        "champion_label": CHAMPION_LABELS.get(champion_key, champion_key),
        "horizon_minutes": (
            bundle.horizon_minutes if bundle is not None else HORIZON_STEPS * STEP_MINUTES
        ),
        "window_minutes": (
            getattr(bundle, "window_steps", WINDOW_STEPS)
            * getattr(bundle, "step_minutes", STEP_MINUTES)
        ),
        "threshold": getattr(bundle, "threshold", None),
        "trained_at": None,
        "metrics": None,
    }

    if champion_metrics:
        onset = champion_metrics.get("waste_onset") or {}
        anticipation = champion_metrics.get("anticipation") or {}
        info["metrics"] = {
            "f1": champion_metrics.get("waste", {}).get("f1"),
            "precision": champion_metrics.get("waste", {}).get("precision"),
            "recall": champion_metrics.get("waste", {}).get("recall"),
            "pr_auc": champion_metrics.get("waste", {}).get("pr_auc"),
            "f1_onset": onset.get("f1"),
            "temp_mae": champion_metrics.get("temp_mae"),
            "occ_mae": champion_metrics.get("occ_mae"),
            "lead_mean_min": anticipation.get("lead_mean_min"),
            "anticipated_pct": anticipation.get("anticipated_pct"),
        }

    try:
        from .models import EnergyWasteModelRegistry

        registry = EnergyWasteModelRegistry.objects.filter(is_active=True).first()
        if registry is not None:
            info["trained_at"] = registry.trained_at.isoformat()
            info["registry_id"] = registry.pk
    except Exception:
        pass

    return info


# ---------------------------------------------------------------------------
# Récupération des fenêtres de mesures
# ---------------------------------------------------------------------------
def _series_for_type(room, sensor_type, limit):
    """Dernières `limit` mesures réelles (les valeurs imputées sont exclues)."""
    sensor = room.sensors.filter(sensor_type=sensor_type).first()
    if not sensor:
        return None, None, None
    rows = list(
        SensorData.objects.filter(sensor=sensor, is_imputed=False).order_by("-timestamp")[:limit]
    )
    if len(rows) < max(8, limit // 3):
        return sensor, None, None
    rows = list(reversed(rows))
    return sensor, [float(r.normalized_value) for r in rows], [r.timestamp for r in rows]


def _pad_or_trim(values, target, fill=None):
    """Ajuste une série à `target` points (padding amont par la 1re valeur)."""
    if values is None:
        return [fill] * target if fill is not None else None
    if len(values) >= target:
        return values[-target:]
    return [values[0]] * (target - len(values)) + list(values)


def _trust_for_sensors(sensors) -> dict:
    """Agrège le Trust de plusieurs capteurs : le pire statut décide."""
    statuses, scores = [], []
    for sensor in sensors:
        if sensor is None:
            continue
        payload = get_sensor_trust_payload(sensor)
        if not payload.get("trust_available"):
            statuses.append("unknown")
            continue
        statuses.append(payload.get("trust_status") or "unknown")
        if payload.get("trust_score") is not None:
            scores.append(payload["trust_score"])

    if not statuses:
        return {
            "trust_available": False,
            "trust_status": "unknown",
            "trust_status_label": TRUST_LABELS["unknown"],
            "trust_score": None,
            "trust_blocks_prediction": False,
            "trust_is_reliable": None,
        }

    priority = {"offline": 3, "suspect": 2, "unknown": 1, "reliable": 0}
    worst = max(statuses, key=lambda s: priority.get(s, 1))
    return {
        "trust_available": True,
        "trust_status": worst,
        "trust_status_label": TRUST_LABELS.get(worst, worst),
        "trust_score": round(sum(scores) / len(scores), 1) if scores else None,
        "trust_blocks_prediction": worst in TRUST_BLOCKING,
        "trust_is_reliable": worst == "reliable",
    }


# ---------------------------------------------------------------------------
# Prédiction
# ---------------------------------------------------------------------------
def predict_room_waste(room, bundle=None) -> dict | None:
    """
    Prédit le risque de gaspillage d'une pièce à l'horizon du modèle.

    Retourne `None` si aucun modèle n'est chargé, sinon un dictionnaire dont
    `available` indique si la prédiction a pu être calculée et
    `blocked_by_trust` si elle est masquée pour cause de capteur non fiable.
    """
    bundle = bundle or get_bundle()
    if bundle is None:
        return None

    window = int(getattr(bundle, "window_steps", WINDOW_STEPS))
    limit = max(window, 30)
    temp_s, temp_v, temp_ts = _series_for_type(room, "temperature", limit)
    hum_s, hum_v, _ = _series_for_type(room, "humidity", limit)
    co2_s, co2_v, _ = _series_for_type(room, "co2", limit)
    motion_s, motion_v, motion_ts = _series_for_type(room, "motion", limit)

    trust = _trust_for_sensors([temp_s, motion_s])

    if temp_v is None or motion_v is None:
        return {
            "available": False,
            "reason": "Historique température / présence insuffisant",
            **trust,
        }

    temp_v = _pad_or_trim(temp_v, window)
    motion_v = _pad_or_trim(motion_v, window)
    # Humidité et CO₂ sont facultatifs : valeurs neutres si le capteur manque,
    # exactement comme à l'entraînement (voir make_db_frame).
    hum_v = _pad_or_trim(hum_v, window, fill=45.0)
    co2_v = _pad_or_trim(co2_v, window, fill=450.0)

    last_ts = temp_ts[-1] if temp_ts else timezone.now()
    try:
        pred = bundle.predict_window(temp_v, hum_v, co2_v, motion_v, last_ts)
    except Exception:
        logger.exception("Anticipation énergie : échec de prédiction pièce %s", room.id)
        return {"available": False, "reason": "Erreur de prédiction", **trust}

    if trust.get("trust_blocks_prediction"):
        return {
            "available": True,
            "blocked_by_trust": True,
            "reason": "Prédiction masquée : capteur température/présence non fiable",
            **{**pred, "waste_risk": 0},
            **trust,
        }

    return {
        "available": True,
        "blocked_by_trust": False,
        "reason": None,
        **pred,
        **trust,
    }


def predict_rooms_waste(rooms, bundle=None) -> dict:
    """Prédictions indexées par identifiant de pièce."""
    bundle = bundle or get_bundle()
    return {room.id: predict_room_waste(room, bundle=bundle) for room in rooms}


def is_predicted_at_risk(pred: dict | None) -> bool:
    """Règle d'affichage : décision du modèle ou probabilité au-delà du seuil de vigilance."""
    if not pred or not pred.get("available") or pred.get("blocked_by_trust"):
        return False
    proba = pred.get("waste_proba")
    return bool(pred.get("waste_risk")) or (
        proba is not None and float(proba) >= RISK_PROBA_THRESHOLD
    )


def apply_prediction_to_payload(item: dict, pred: dict | None) -> dict:
    """Injecte prédiction et Trust dans un dictionnaire de pièce du dashboard."""
    item["prediction"] = pred
    item["predicted_waste"] = is_predicted_at_risk(pred)
    if pred:
        item["waste_proba"] = pred.get("waste_proba")
        item["temp_pred"] = pred.get("temp_pred")
        item["occ_pred"] = pred.get("occ_pred")
        item["horizon_minutes"] = pred.get("horizon_minutes")
        item["prediction_method"] = pred.get("method")
        item["trust_status"] = pred.get("trust_status")
        item["trust_status_label"] = pred.get("trust_status_label")
        item["trust_blocks_prediction"] = pred.get("trust_blocks_prediction")
        item["trust_score"] = pred.get("trust_score")
    else:
        item["waste_proba"] = None
        item["temp_pred"] = None
        item["occ_pred"] = None
        item["horizon_minutes"] = None
        item["prediction_method"] = None
    return item


def enrich_energy_rooms(rooms_payload: list, rooms_qs) -> list:
    """Ajoute prédiction + Trust à chaque pièce déjà listée par le dashboard."""
    by_id = {room.id: room for room in rooms_qs}
    bundle = get_bundle()
    for item in rooms_payload:
        room = by_id.get(item.get("room_id"))
        apply_prediction_to_payload(
            item, predict_room_waste(room, bundle=bundle) if room is not None else None
        )
    return rooms_payload
