"""
Axe 3 — Alertes préventives de gaspillage énergétique.

Les règles de `EnergyAgent` sont synchrones : elles constatent le gaspillage
une fois qu'il a commencé. Ce module exploite le modèle d'anticipation pour
prévenir l'opérateur *avant* le franchissement du seuil, avec les garde-fous
attendus en production :

  - filtre Trust : aucune alerte sur une pièce dont le capteur de température
    ou de présence est suspect ou hors service ;
  - pas de doublon avec la règle : si le gaspillage est déjà constaté,
    l'alerte préventive n'a plus d'objet ;
  - cooldown propre à l'agent pour éviter la répétition à chaque passage.

Le balayage est périodique (Celery Beat `anticipate_energy_waste_task`
toutes les 15 min, ou `manage.py anticipate_energy_waste`) plutôt que
déclenché à chaque mesure MQTT : une inférence séquentielle par pièce
est trop coûteuse pour le chemin temps réel.
"""
from __future__ import annotations

import logging

from alerts.models import Alert
from building.models import Room

from .energy_logic import (
    get_room_alert_sensor,
    has_open_energy_alert,
    has_recent_energy_alert,
    should_raise_energy_alert,
)

logger = logging.getLogger(__name__)

AGENT_NAME = "EnergyForecastAgent"
# Probabilité minimale pour créer une alerte : plus exigeant que le seuil
# d'affichage du dashboard, car ici on interpelle un opérateur.
MIN_ALERT_PROBA = 0.6
HIGH_SEVERITY_PROBA = 0.85


def _severity_for(proba: float) -> str:
    return "medium" if proba < HIGH_SEVERITY_PROBA else "high"


def _build_message(pred: dict) -> str:
    proba = float(pred.get("waste_proba") or 0)
    horizon = pred.get("horizon_minutes")
    temp_pred = pred.get("temp_pred")
    occ_pred = pred.get("occ_pred")
    parts = [
        f"Gaspillage énergétique probable dans les {horizon} min "
        f"(probabilité {proba:.0%})"
    ]
    if temp_pred is not None:
        parts.append(f"T prévue {temp_pred}°C")
    if occ_pred is not None:
        parts.append(f"occupation prévue {float(occ_pred):.0%}")
    return " — ".join(parts)


def run_energy_anticipation(
    building_id=None,
    building_ids=None,
    min_proba: float = MIN_ALERT_PROBA,
    cooldown_minutes: int | None = None,
    dry_run: bool = False,
) -> dict:
    """
    Balaie les pièces et crée les alertes préventives justifiées.

    Retourne un compte rendu : pièces examinées, alertes créées, et les motifs
    d'exclusion (Trust, cooldown, gaspillage déjà constaté…).
    """
    from ml_engine.energy_waste_service import get_bundle, predict_room_waste

    summary = {
        "rooms_scanned": 0,
        "alerts_created": 0,
        "skipped_no_prediction": 0,
        "skipped_trust": 0,
        "skipped_below_threshold": 0,
        "skipped_already_wasting": 0,
        "skipped_cooldown": 0,
        "model_available": False,
        "dry_run": dry_run,
        "alerts": [],
    }

    bundle = get_bundle()
    if bundle is None:
        logger.warning("Anticipation énergie : aucun modèle chargé")
        return summary
    summary["model_available"] = True

    rooms = Room.objects.select_related("floor", "floor__building").prefetch_related("sensors")
    if building_id is not None:
        rooms = rooms.filter(floor__building_id=building_id)
    elif building_ids is not None:
        rooms = rooms.filter(floor__building_id__in=building_ids)

    for room in rooms:
        summary["rooms_scanned"] += 1

        pred = predict_room_waste(room, bundle=bundle)
        if not pred or not pred.get("available"):
            summary["skipped_no_prediction"] += 1
            continue
        if pred.get("blocked_by_trust"):
            summary["skipped_trust"] += 1
            continue

        proba = float(pred.get("waste_proba") or 0)
        if proba < min_proba:
            summary["skipped_below_threshold"] += 1
            continue

        # Le gaspillage est déjà en cours : c'est le domaine des règles.
        if should_raise_energy_alert(room) or has_open_energy_alert(room):
            summary["skipped_already_wasting"] += 1
            continue

        cooldown_kwargs = (
            {"cooldown_minutes": cooldown_minutes} if cooldown_minutes is not None else {}
        )
        if has_recent_energy_alert(room, agent_name=AGENT_NAME, **cooldown_kwargs):
            summary["skipped_cooldown"] += 1
            continue

        sensor = get_room_alert_sensor(room)
        if sensor is None:
            summary["skipped_no_prediction"] += 1
            continue

        message = _build_message(pred)
        summary["alerts"].append(
            {
                "room_id": room.id,
                "room_name": room.name,
                "building_name": room.floor.building.name,
                "waste_proba": proba,
                "temp_pred": pred.get("temp_pred"),
                "horizon_minutes": pred.get("horizon_minutes"),
                "method": pred.get("method"),
                "severity": _severity_for(proba),
                "message": message,
            }
        )

        if not dry_run:
            Alert.objects.create(
                sensor=sensor,
                severity=_severity_for(proba),
                message=message,
                category="energy",
                agent_name=AGENT_NAME,
                status="open",
            )
        summary["alerts_created"] += 1

    return summary
