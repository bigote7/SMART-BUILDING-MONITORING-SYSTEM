from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone

from alerts.models import Alert
from alerts.recommendations import recommend_action
from ai_engine.energy_logic import (
    get_empty_for_seconds,
    get_latest_temperature,
    should_raise_energy_alert,
)
from ai_engine.rules import NO_MOTION_THRESHOLD, TEMP_ENERGY_THRESHOLD
from building.models import Room
from ml_engine.ml.inference import predict_forecast_for_sensor
from ml_engine.models import MLAnomalyResult
from ml_engine.occupancy_service import room_occupancy_summary
from ml_engine.services import run_ml_forecasting_for_room_by_operator
from ml_engine.trust_service import get_sensor_trust_payload

from accounts.decorators import operator_required

from .models import Sensor, SensorData

TYPE_LABELS = {
    "temperature": "Température",
    "humidity": "Humidité",
    "co2": "CO₂",
    "smoke": "Fumée",
    "motion": "Présence",
    "light": "Luminosité",
    "water_flow": "Débit eau",
}

TYPE_ICONS = {
    "temperature": "fa-temperature-half",
    "humidity": "fa-droplet",
    "co2": "fa-cloud",
    "smoke": "fa-smog",
    "motion": "fa-person-walking",
    "light": "fa-lightbulb",
    "water_flow": "fa-faucet",
}

LEVEL_LABELS = {
    "reliable": "Élevée",
    "suspect": "Moyenne",
    "offline": "Basse",
    "unknown": "Non évaluée",
}

# Les unités stockées sont techniques ("C", "state") : on les rend lisibles côté UI.
UNIT_LABELS = {"C": "°C", "state": ""}


def format_sensor_value(sensor_type, value, unit):
    if value is None:
        return "—"
    if sensor_type == "motion":
        return "Présence" if float(value) == 1 else "Vide"
    if sensor_type == "smoke":
        return "Fumée détectée" if float(value) == 1 else "Aucune fumée"
    unit_label = UNIT_LABELS.get(unit, unit or "")
    return f"{float(value):.2f} {unit_label}".strip()


def _latest_sensor_value(room, sensor_type):
    sensor = room.sensors.filter(sensor_type=sensor_type, status="active").first()
    if not sensor:
        return None
    latest = sensor.data.order_by("-timestamp").first()
    if not latest:
        return None
    return latest.normalized_value


def _trust_level_meta(status):
    st = status if status in LEVEL_LABELS else "unknown"
    return {
        "level": st,
        "level_label": LEVEL_LABELS[st],
        "level_short": {
            "reliable": "Fiable",
            "suspect": "Suspect",
            "offline": "Hors service",
            "unknown": "Non évalué",
        }[st],
    }


@login_required
@operator_required
def operator_room_detail(request, room_id):
    try:
        from ml_engine.live_ticks import maybe_refresh_live_data

        maybe_refresh_live_data(force=False)
    except Exception:
        pass

    room = get_object_or_404(
        Room.objects.select_related("floor", "floor__building")
        .filter(floor__building__operators=request.user)
        .distinct(),
        id=room_id,
    )
    building = room.floor.building
    floor = room.floor

    sensors = Sensor.objects.filter(room=room).order_by("sensor_type", "sensor_code")

    sensor_cards = []
    counts = {"reliable": 0, "suspect": 0, "offline": 0, "unknown": 0}
    score_sum = 0
    scored_n = 0

    for sensor in sensors:
        last_data = (
            SensorData.objects.filter(sensor=sensor).order_by("-timestamp").first()
        )
        ml_result = None
        if last_data:
            ml_result = (
                MLAnomalyResult.objects.filter(sensor_data=last_data)
                .select_related("model")
                .first()
            )

        trust = get_sensor_trust_payload(sensor)
        status = trust.get("trust_status") if trust.get("trust_available") else None
        level = _trust_level_meta(status)
        counts[level["level"]] += 1
        if trust.get("trust_score") is not None:
            score_sum += trust["trust_score"]
            scored_n += 1

        recommendation = recommend_action(
            kind="trust",
            trust_status=status or "unknown",
        )

        sensor_cards.append(
            {
                "sensor": sensor,
                "last_data": last_data,
                "value_display": format_sensor_value(
                    sensor.sensor_type,
                    last_data.normalized_value if last_data else None,
                    last_data.normalized_unit if last_data else None,
                ),
                "ml_result": ml_result,
                "trust": trust,
                "type_label": TYPE_LABELS.get(sensor.sensor_type, sensor.sensor_type),
                "type_icon": TYPE_ICONS.get(sensor.sensor_type, "fa-microchip"),
                "level": level["level"],
                "level_label": level["level_label"],
                "level_short": level["level_short"],
                "recommendation": recommendation,
                "can_forecast": sensor.sensor_type in ("temperature", "humidity", "co2"),
            }
        )

    alerts_raw = list(
        Alert.objects.filter(sensor__room=room)
        .select_related("sensor", "handled_by")
        .order_by("-created_at")[:15]
    )
    severity_fr = {"high": "Élevée", "medium": "Moyenne", "low": "Basse"}
    category_fr = {
        "energy": "Énergie",
        "security": "Occupation",
        "comfort": "Confort",
        "air_quality": "Qualité d'air",
        "lighting": "Éclairage",
        "water": "Eau",
        "other": "Autre",
    }
    alerts = []
    for a in alerts_raw:
        kind = (
            "energy_forecast"
            if a.agent_name == "EnergyForecastAgent"
            else ("energy_detected" if a.category == "energy" else a.category or "other")
        )
        alerts.append(
            {
                "id": a.id,
                "sensor_code": a.sensor.sensor_code,
                "severity": a.severity,
                "severity_label": severity_fr.get(a.severity, a.severity),
                "status": a.status,
                "status_label": "Ouverte" if a.status == "open" else "Résolue",
                "message": a.message,
                "agent_name": a.agent_name,
                "category": a.category,
                "category_label": category_fr.get(a.category, a.category or "—"),
                "created_at": a.created_at,
                "handled_by": a.handled_by,
                "recommendation": recommend_action(
                    kind=kind,
                    category=a.category,
                    agent_name=a.agent_name,
                ),
            }
        )
    open_alerts = [a for a in alerts if a["status"] == "open"]
    latest_alert = alerts[0] if alerts else None
    open_energy_alerts = [
        a for a in open_alerts if a["category"] == "energy"
    ]

    temperature = get_latest_temperature(room)
    co2 = _latest_sensor_value(room, "co2")
    motion_value = _latest_sensor_value(room, "motion")
    if motion_value is None:
        motion_label = "—"
    else:
        motion_label = "Occupée" if int(float(motion_value)) == 1 else "Vide"
    empty_for_seconds = get_empty_for_seconds(room)
    energy_condition_active = should_raise_energy_alert(
        room, temp_value=temperature
    )
    if empty_for_seconds is None:
        empty_for_label = "indéterminée"
    elif empty_for_seconds < 60:
        empty_for_label = f"{empty_for_seconds} s"
    else:
        empty_for_label = f"{empty_for_seconds // 60} min"

    unreliable_count = counts["suspect"] + counts["offline"]
    if unreliable_count:
        data_quality = {
            "level": "warning",
            "title": "Données à vérifier",
            "text": (
                f"{unreliable_count} capteur(s) suspect(s) ou hors service. "
                "Interpréter la détection avec prudence."
            ),
        }
    else:
        data_quality = {
            "level": "ok",
            "title": "Données fiables",
            "text": (
                "Les capteurs sont verts : leurs mesures sont crédibles. "
                "Cela ne signifie pas que la pièce est sans problème."
            ),
        }

    if energy_condition_active:
        situation = {
            "level": "danger",
            "title": "Gaspillage toujours en cours",
            "text": (
                f"Pièce vide depuis {empty_for_label} et température à "
                f"{temperature:.1f} °C (seuil {TEMP_ENERGY_THRESHOLD} °C)."
            ),
            "action": "Baisser ou couper le chauffage, puis contrôler la pièce.",
        }
        if open_energy_alerts:
            alert_followup = {
                "level": "danger",
                "title": "Alerte à prendre en charge",
                "text": "Cliquez sur « J’ai pris en charge » après avoir lancé l’intervention.",
            }
        else:
            alert_followup = {
                "level": "warning",
                "title": "Alerte acquittée, problème encore présent",
                "text": (
                    "L’acquittement confirme la lecture de l’alerte ; "
                    "il ne refroidit pas la pièce. Vérifiez l’action sur place."
                ),
            }
    elif open_alerts:
        situation = {
            "level": "warning",
            "title": "Alerte ouverte à vérifier",
            "text": open_alerts[0]["message"],
            "action": open_alerts[0]["recommendation"],
        }
        alert_followup = {
            "level": "warning",
            "title": "Intervention attendue",
            "text": "Consultez le motif, agissez, puis acquittez l’alerte.",
        }
    else:
        situation = {
            "level": "ok",
            "title": "Situation normale",
            "text": (
                f"Aucun gaspillage détecté : le seuil est une absence de "
                f"{NO_MOTION_THRESHOLD} s avec T > {TEMP_ENERGY_THRESHOLD} °C."
            ),
            "action": "Aucune action urgente.",
        }
        alert_followup = {
            "level": "ok",
            "title": "Aucune alerte à traiter",
            "text": "La pièce reste sous surveillance automatique.",
        }

    occupancy = room_occupancy_summary(room)

    total = len(sensor_cards)
    avg_score = round(score_sum / scored_n) if scored_n else None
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

    kpis = {
        "sensors_total": total,
        "reliable": counts["reliable"],
        "suspect": counts["suspect"],
        "offline": counts["offline"],
        "unknown": counts["unknown"],
        "reliable_pct": round(100 * counts["reliable"] / total) if total else 0,
        "avg_score": avg_score,
        "health_score": health_score,
        "open_alerts": len(open_alerts),
        "alerts_total": len(alerts),
    }

    return render(
        request,
        "sensors/operator_room_detail.html",
        {
            "room": room,
            "floor": floor,
            "building": building,
            "sensors": sensors,
            "sensor_cards": sensor_cards,
            "alerts": alerts,
            "open_alerts": open_alerts,
            "latest_alert": latest_alert,
            "situation": situation,
            "data_quality": data_quality,
            "alert_followup": alert_followup,
            "energy_condition_active": energy_condition_active,
            "temperature": temperature,
            "co2": co2,
            "motion_label": motion_label,
            "empty_for_label": empty_for_label,
            "occupancy": occupancy,
            "kpis": kpis,
        },
    )


@login_required
@operator_required
def room_sensor_data_json(request, room_id):
    room = get_object_or_404(
        Room.objects.filter(floor__building__operators=request.user).distinct(),
        id=room_id,
    )

    sensors = Sensor.objects.filter(room=room).order_by("sensor_type", "sensor_code")
    now = timezone.now()
    data = []
    ml_sensor_types = ["temperature", "humidity", "co2"]

    for sensor in sensors:
        last_data = (
            SensorData.objects.filter(sensor=sensor).order_by("-timestamp").first()
        )

        freshness_status = "offline"
        freshness_message = "Aucune donnée reçue"

        if last_data:
            age_seconds = (now - last_data.timestamp).total_seconds()
            # Seuils réalistes IoT / ticks Celery (~2 min)
            if age_seconds < 300:
                freshness_status = "active"
                freshness_message = "Données récentes"
            elif age_seconds < 900:
                freshness_status = "warning"
                freshness_message = "Données un peu anciennes"
            else:
                freshness_status = "offline"
                freshness_message = "Aucune donnée récente"

        ml_available = False
        ml_is_anomaly = False
        ml_score = None

        if last_data and sensor.sensor_type in ml_sensor_types:
            ml_result = MLAnomalyResult.objects.filter(sensor_data=last_data).first()
            if ml_result:
                ml_available = True
                ml_is_anomaly = ml_result.is_anomaly
                ml_score = ml_result.score

        trust = get_sensor_trust_payload(sensor)
        status = trust.get("trust_status") if trust.get("trust_available") else None
        level = _trust_level_meta(status)

        data.append(
            {
                "sensor_code": sensor.sensor_code,
                "sensor_type": sensor.sensor_type,
                "type_label": TYPE_LABELS.get(sensor.sensor_type, sensor.sensor_type),
                "mqtt_topic": sensor.mqtt_topic,
                "status": sensor.status,
                "raw_value": last_data.raw_value if last_data else None,
                "raw_unit": last_data.raw_unit if last_data else None,
                "value": last_data.normalized_value if last_data else None,
                "unit": last_data.normalized_unit if last_data else None,
                "timestamp": last_data.timestamp.isoformat() if last_data else None,
                "freshness_status": freshness_status,
                "freshness_message": freshness_message,
                "ml_available": ml_available,
                "ml_is_anomaly": ml_is_anomaly,
                "ml_score": ml_score,
                "level": level["level"],
                "level_label": level["level_label"],
                "level_short": level["level_short"],
                **trust,
            }
        )

    return JsonResponse(data, safe=False)


@login_required
@operator_required
def operator_run_forecast_room(request, room_id):
    if request.method != "POST":
        return JsonResponse(
            {"status": "error", "message": "Méthode non autorisée. Utilisez POST."},
            status=405,
        )

    room = get_object_or_404(
        Room.objects.filter(floor__building__operators=request.user).distinct(),
        id=room_id,
    )

    try:
        results = run_ml_forecasting_for_room_by_operator(room)
        return JsonResponse(
            {"status": "success", "room_id": room.id, "results": results}
        )
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=500)


@login_required
@operator_required
def operator_run_forecast_sensor(request, sensor_id):
    if request.method != "POST":
        return JsonResponse(
            {"status": "error", "message": "Méthode non autorisée. Utilisez POST."},
            status=405,
        )

    sensor = get_object_or_404(
        Sensor.objects.filter(
            room__floor__building__operators=request.user,
            sensor_type__in=["temperature", "humidity", "co2"],
            status="active",
        ).distinct(),
        id=sensor_id,
    )

    try:
        result = predict_forecast_for_sensor(sensor)
        return JsonResponse({"status": "success", "result": result})
    except Exception as e:
        return JsonResponse({"status": "error", "message": str(e)}, status=500)
