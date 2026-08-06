# ai_engine/energy_service.py
"""Agrégation énergie pour dashboards / API."""
import logging
from datetime import timedelta

from django.db.models import Count
from django.utils import timezone

from alerts.models import Alert

from .energy_logic import (
    get_empty_for_seconds,
    get_latest_temperature,
    is_room_empty_long_enough,
    should_raise_energy_alert,
)
from .rules import NO_MOTION_THRESHOLD, TEMP_ENERGY_THRESHOLD

logger = logging.getLogger(__name__)


def _rooms_queryset(building_id=None, building_ids=None):
    from building.models import Room

    qs = Room.objects.select_related("floor", "floor__building").prefetch_related(
        "sensors"
    )
    if building_id is not None:
        qs = qs.filter(floor__building_id=building_id)
    elif building_ids is not None:
        qs = qs.filter(floor__building_id__in=building_ids)
    return qs.order_by("floor__building__name", "floor__number", "name")


def _apply_building_filters(alert_qs, building_id=None, building_ids=None):
    if building_id is not None:
        return alert_qs.filter(sensor__room__floor__building_id=building_id)
    if building_ids is not None:
        return alert_qs.filter(sensor__room__floor__building_id__in=building_ids)
    return alert_qs


def _serialize_alert(alert):
    return {
        "id": alert.id,
        "severity": alert.severity,
        "status": alert.status,
        "message": alert.message,
        "agent_name": alert.agent_name,
        "created_at": alert.created_at.isoformat(),
        "resolved_at": alert.resolved_at.isoformat() if alert.resolved_at else None,
        "room_id": alert.sensor.room_id,
        "room_name": alert.sensor.room.name,
        "sensor_code": alert.sensor.sensor_code,
    }


def _room_base_payload(room, open_alert=None, at_risk_now=False):
    temp = get_latest_temperature(room)
    empty_for = get_empty_for_seconds(room)
    return {
        "room_id": room.id,
        "room_name": room.name,
        "building_id": room.floor.building_id,
        "building_name": room.floor.building.name,
        "floor_number": room.floor.number,
        "temperature": temp,
        "is_empty": is_room_empty_long_enough(room),
        "empty_for_seconds": empty_for,
        "threshold_temp": TEMP_ENERGY_THRESHOLD,
        "threshold_empty_seconds": NO_MOTION_THRESHOLD,
        "at_risk_now": at_risk_now,
        "alert_id": open_alert.id if open_alert else None,
        "severity": open_alert.severity if open_alert else (
            "high" if at_risk_now else "medium"
        ),
        "message": (
            open_alert.message
            if open_alert
            else (
                f"Gaspillage énergétique : {temp}°C "
                f"sans présence depuis {NO_MOTION_THRESHOLD}s"
                if at_risk_now and temp is not None
                else "Surveillance énergétique"
            )
        ),
    }


def _attach_prediction(payload, pred, risk_threshold):
    if not pred:
        return payload
    payload["prediction"] = pred
    payload["waste_proba"] = pred.get("waste_proba")
    payload["temp_pred"] = pred.get("temp_pred")
    payload["occ_pred"] = pred.get("occ_pred")
    payload["horizon_minutes"] = pred.get("horizon_minutes")
    payload["prediction_method"] = pred.get("method")
    payload["trust_status"] = pred.get("trust_status")
    payload["trust_status_label"] = pred.get("trust_status_label")
    payload["trust_blocks_prediction"] = pred.get("trust_blocks_prediction")
    payload["trust_score"] = pred.get("trust_score")
    blocked = bool(pred.get("blocked_by_trust"))
    proba = float(pred.get("waste_proba") or 0)
    payload["predicted_waste"] = (
        not blocked
        and (bool(pred.get("waste_risk")) or proba >= risk_threshold)
    )
    return payload


def get_energy_overview(building_id=None, building_ids=None):
    """
    Vue d'ensemble énergétique + anticipation axe 3 (ML) + Trust.
    """
    now = timezone.now()
    since_24h = now - timedelta(hours=24)
    since_7d = now - timedelta(days=7)

    alert_qs = Alert.objects.filter(category="energy").select_related(
        "sensor", "sensor__room", "sensor__room__floor", "sensor__room__floor__building"
    )
    alert_qs = _apply_building_filters(
        alert_qs, building_id=building_id, building_ids=building_ids
    )

    open_alerts = list(alert_qs.filter(status="open").order_by("-created_at"))
    open_by_room_id = {a.sensor.room_id: a for a in open_alerts}

    alerts_24h = alert_qs.filter(created_at__gte=since_24h).count()
    alerts_7d = alert_qs.filter(created_at__gte=since_7d).count()

    rooms_qs = list(_rooms_queryset(building_id, building_ids=building_ids))

    anticipation = {
        "model_available": False,
        "method": None,
        "champion": None,
        "champion_label": None,
        "horizon_minutes": None,
        "window_minutes": None,
        "threshold": None,
        "trained_at": None,
        "metrics": None,
        "predicted_count": 0,
        "blocked_by_trust": 0,
    }
    rooms_monitored = []
    predicted_waste = []
    rooms_at_risk = []

    bundle = None
    risk_threshold = 0.45
    try:
        from ml_engine.energy_waste_service import (
            RISK_PROBA_THRESHOLD,
            get_bundle,
            get_model_info,
            predict_room_waste,
        )

        risk_threshold = RISK_PROBA_THRESHOLD
        bundle = get_bundle()
        if bundle is not None:
            info = get_model_info()
            anticipation.update(
                {
                    "model_available": True,
                    "method": info.get("method"),
                    "champion": info.get("champion"),
                    "champion_label": info.get("champion_label"),
                    "horizon_minutes": info.get("horizon_minutes"),
                    "window_minutes": info.get("window_minutes"),
                    "threshold": info.get("threshold"),
                    "trained_at": info.get("trained_at"),
                    "metrics": info.get("metrics"),
                }
            )
    except Exception:
        logger.exception("Anticipation énergie indisponible pour le dashboard")
        bundle = None

    for room in rooms_qs:
        open_alert = open_by_room_id.get(room.id)
        at_risk_now = should_raise_energy_alert(room)
        payload = _room_base_payload(room, open_alert, at_risk_now)

        pred = None
        if bundle is not None:
            try:
                pred = predict_room_waste(room, bundle=bundle)
            except Exception:
                pred = None
            payload = _attach_prediction(payload, pred, risk_threshold)
            if pred and pred.get("blocked_by_trust"):
                anticipation["blocked_by_trust"] += 1

        rooms_monitored.append(payload)

        if open_alert or at_risk_now:
            rooms_at_risk.append(payload)
        elif payload.get("predicted_waste"):
            demo = dict(payload)
            proba = float(demo.get("waste_proba") or 0)
            demo["severity"] = "medium"
            demo["message"] = (
                f"Risque anticipé (~{demo.get('horizon_minutes')} min) : "
                f"proba {proba:.0%}, T prévue {demo.get('temp_pred')}°C"
            )
            predicted_waste.append(demo)

    anticipation["predicted_count"] = sum(
        1 for r in rooms_monitored if r.get("predicted_waste")
    )

    recent_alerts = [
        _serialize_alert(a) for a in alert_qs.order_by("-created_at")[:20]
    ]

    top_rooms = list(
        alert_qs.filter(created_at__gte=since_7d)
        .values(
            "sensor__room_id",
            "sensor__room__name",
            "sensor__room__floor__building__name",
        )
        .annotate(alert_count=Count("id"))
        .order_by("-alert_count")[:10]
    )
    top_rooms = [
        {
            "room_id": row["sensor__room_id"],
            "room_name": row["sensor__room__name"],
            "building_name": row["sensor__room__floor__building__name"],
            "alert_count": row["alert_count"],
        }
        for row in top_rooms
    ]

    return {
        "generated_at": now.isoformat(),
        "building_id": building_id,
        "kpis": {
            "open_alerts": len(open_alerts),
            "alerts_24h": alerts_24h,
            "alerts_7d": alerts_7d,
            "rooms_at_risk": len(rooms_at_risk),
            "predicted_waste": anticipation["predicted_count"],
            "trust_blocked": anticipation["blocked_by_trust"],
        },
        "rooms_at_risk": rooms_at_risk,
        "predicted_waste_rooms": predicted_waste,
        "rooms_monitored": rooms_monitored,
        "anticipation": anticipation,
        "recent_alerts": recent_alerts,
        "top_rooms_7d": top_rooms,
        "rules": {
            "no_motion_threshold_seconds": NO_MOTION_THRESHOLD,
            "temp_energy_threshold": TEMP_ENERGY_THRESHOLD,
        },
    }
