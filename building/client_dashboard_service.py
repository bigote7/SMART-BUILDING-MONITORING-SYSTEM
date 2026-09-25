"""Agrégation dashboard client — réutilise les services existants, sans fausses métriques."""
from __future__ import annotations

from collections import defaultdict
from datetime import timedelta

from django.db.models import Avg
from django.db.models.functions import TruncHour
from django.utils import timezone

from ai_engine.energy_service import get_energy_overview
from ai_engine.rules import CO2_MAX, HUMIDITY_MIN, HUMIDITY_MAX, TEMP_ENERGY_THRESHOLD
from alerts.overview import get_alerts_overview
from building.health_service import get_building_health_overview
from building.models import Room
from ml_engine.trust_overview import get_trust_overview
from sensors.models import Sensor, SensorData

COMFORT_TEMP_MIN = 19
COMFORT_TEMP_MAX = 24

TYPE_LABELS_FR = {
    "temperature": "Température",
    "humidity": "Humidité",
    "co2": "CO₂",
    "motion": "Présence",
    "smoke": "Fumée",
    "light": "Luminosité",
    "water_flow": "Débit eau",
}


def _score_status_label(score: int | None) -> str:
    if score is None:
        return "N/A"
    if score >= 90:
        return "Excellent"
    if score >= 75:
        return "Bon"
    if score >= 55:
        return "Correct"
    return "À surveiller"


def _overall_summary(health: dict) -> str:
    dims = health.get("dimensions") or {}
    if not dims:
        return "Aucune donnée de supervision disponible pour ce bâtiment."
    level = health.get("level")
    if level == "ok":
        return (
            "Le bâtiment présente actuellement un bon niveau de confort, "
            "de qualité d'air et de fiabilité des capteurs."
        )
    if level == "watch":
        return (
            "Des points de vigilance ont été détectés : consultez les actions "
            "recommandées ci-dessous."
        )
    return (
        "Des problèmes nécessitent votre attention. "
        "Consultez les actions prioritaires."
    )


def _format_relative_seconds(seconds: int | None) -> str:
    if seconds is None:
        return "—"
    if seconds < 60:
        return f"{seconds} s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    hours = minutes // 60
    rest = minutes % 60
    return f"{hours} h {rest} min" if rest else f"{hours} h"


def _building_live_metrics(building_id: int) -> dict:
    rooms = Room.objects.filter(floor__building_id=building_id).prefetch_related(
        "sensors"
    )
    temps, hums, co2s = [], [], []
    occupied = 0
    motion_rooms = 0

    for room in rooms:
        for sensor_type, bucket in (
            ("temperature", temps),
            ("humidity", hums),
            ("co2", co2s),
        ):
            sensor = next(
                (s for s in room.sensors.all() if s.sensor_type == sensor_type and s.status == "active"),
                None,
            )
            if not sensor:
                continue
            latest = sensor.data.order_by("-timestamp").first()
            if latest and latest.normalized_value is not None:
                bucket.append(float(latest.normalized_value))

        motion = next(
            (s for s in room.sensors.all() if s.sensor_type == "motion" and s.status == "active"),
            None,
        )
        if motion:
            motion_rooms += 1
            latest = motion.data.order_by("-timestamp").first()
            if latest and int(float(latest.normalized_value)) == 1:
                occupied += 1

    def _avg(values):
        return round(sum(values) / len(values), 1) if values else None

    occ_pct = (
        round(100 * occupied / motion_rooms)
        if motion_rooms
        else None
    )
    empty_rooms = (motion_rooms - occupied) if motion_rooms else None

    return {
        "temperature": _avg(temps),
        "humidity": _avg(hums),
        "co2": int(round(_avg(co2s))) if co2s else None,
        "occupancy_pct": occ_pct,
        "occupied_rooms": occupied if motion_rooms else None,
        "empty_rooms": empty_rooms,
        "motion_rooms": motion_rooms,
        "total_rooms": rooms.count(),
        "has_live": bool(temps or hums or co2s or motion_rooms),
    }


def _series_label(dt, hours: int) -> str:
    if hours <= 24:
        return dt.strftime("%H:%M")
    if hours <= 168:
        return dt.strftime("%a %H:%M")
    return dt.strftime("%d/%m")


def _sensor_series(building_id: int, sensor_type: str, hours: int = 24) -> dict:
    since = timezone.now() - timedelta(hours=hours)
    rows = (
        SensorData.objects.filter(
            sensor__room__floor__building_id=building_id,
            sensor__sensor_type=sensor_type,
            sensor__status="active",
            timestamp__gte=since,
        )
        .annotate(bucket=TruncHour("timestamp"))
        .values("bucket")
        .annotate(value=Avg("normalized_value"))
        .order_by("bucket")
    )
    labels = []
    values = []
    for row in rows:
        if row["bucket"]:
            labels.append(_series_label(row["bucket"], hours))
            values.append(round(float(row["value"]), 1))
    return {"labels": labels, "values": values}


def _temperature_series(building_id: int, hours: int = 24) -> dict:
    series = _sensor_series(building_id, "temperature", hours=hours)
    return {
        **series,
        "comfort_min": COMFORT_TEMP_MIN,
        "comfort_max": COMFORT_TEMP_MAX,
        "threshold_high": TEMP_ENERGY_THRESHOLD,
    }


def _co2_series(building_id: int, hours: int = 24) -> dict:
    series = _sensor_series(building_id, "co2", hours=hours)
    return {**series, "threshold_max": CO2_MAX}


def _humidity_series(building_id: int, hours: int = 24) -> dict:
    series = _sensor_series(building_id, "humidity", hours=hours)
    return {
        **series,
        "comfort_min": HUMIDITY_MIN,
        "comfort_max": HUMIDITY_MAX,
    }


def _sensor_groups(trust: dict) -> list:
    sensors = trust.get("sensors") or []
    groups = defaultdict(lambda: {"online": 0, "warning": 0, "offline": 0, "total": 0})
    for row in sensors:
        st = row.get("sensor_type") or "other"
        g = groups[st]
        g["total"] += 1
        status = row.get("trust_status") or "unknown"
        if status == "reliable":
            g["online"] += 1
        elif status == "offline":
            g["offline"] += 1
        elif status == "suspect":
            g["warning"] += 1
        else:
            g["warning"] += 1

    result = []
    for key, counts in sorted(groups.items(), key=lambda x: x[0]):
        result.append(
            {
                "type": key,
                "label": TYPE_LABELS_FR.get(key, key),
                "online": counts["online"],
                "warning": counts["warning"],
                "offline": counts["offline"],
                "total": counts["total"],
            }
        )
    return result


def _severity_priority(severity: str) -> str:
    if severity == "high":
        return "high"
    if severity == "medium":
        return "medium"
    return "low"


def _build_action_cards(open_items: list, energy: dict, building_id: int) -> list:
    cards = []
    for it in open_items[:5]:
        sev = _severity_priority(it.get("severity") or "medium")
        created = it.get("created_at")
        cards.append(
            {
                "priority": "high" if sev == "high" else "medium",
                "priority_label": "Priorité haute" if sev == "high" else "À traiter",
                "type": it.get("kind_label") or "Alerte",
                "room_name": it.get("room_name") or "—",
                "title": it.get("message") or "Anomalie détectée",
                "description": it.get("impact") or it.get("recommendation") or "",
                "time_label": created.strftime("%H:%M") if created else "—",
                "action_label": "Voir les alertes",
                "action_anchor": "#section-alerts",
                "icon": it.get("kind_icon") or "fa-bell",
            }
        )

    rooms_at_risk = len(energy.get("rooms_at_risk") or [])
    if rooms_at_risk and not any(c["type"].startswith("Énergie") for c in cards):
        cards.append(
            {
                "priority": "medium",
                "priority_label": "Optimisation",
                "type": "Opportunité énergétique",
                "room_name": f"{rooms_at_risk} pièce(s)",
                "title": "Risque de gaspillage HVAC",
                "description": (
                    f"{rooms_at_risk} pièce(s) vides avec température élevée "
                    f"(seuil {TEMP_ENERGY_THRESHOLD} °C)."
                ),
                "time_label": "Live",
                "action_label": "Voir l'énergie",
                "action_anchor": "#section-energy",
                "icon": "fa-bolt",
            }
        )
    return cards[:6]


def _build_recommendations(
    open_items: list, energy: dict, trust: dict, health: dict
) -> list:
    recs = []
    risk_n = int((health.get("kpis") or {}).get("rooms_at_risk") or 0)
    if risk_n:
        recs.append(
            {
                "title": "Optimisation HVAC",
                "body": (
                    f"{risk_n} pièce(s) pourraient réduire la consigne "
                    "lorsqu'elles sont inoccupées."
                ),
                "priority": "medium",
                "icon": "fa-fan",
                "action_label": "Voir les opportunités",
                "action_anchor": "#section-energy",
            }
        )

    for it in open_items:
        if it.get("kind") == "occupancy":
            recs.append(
                {
                    "title": "Anomalie d'occupation",
                    "body": f"{it.get('room_name')}: {it.get('message')}",
                    "priority": "high" if it.get("severity") == "high" else "medium",
                    "icon": "fa-users",
                    "action_label": "Investiguer",
                    "action_anchor": "#section-occupation",
                }
            )
            break

    trust_kpis = trust.get("kpis") or {}
    offline = int(trust_kpis.get("offline") or 0)
    suspect = int(trust_kpis.get("suspect") or 0)
    if offline or suspect:
        recs.append(
            {
                "title": "Fiabilité des capteurs",
                "body": (
                    f"{suspect} capteur(s) à vérifier, {offline} hors service. "
                    "Les mesures peuvent être moins fiables."
                ),
                "priority": "medium",
                "icon": "fa-heart-pulse",
                "action_label": "Voir les capteurs",
                "action_anchor": "#section-sensors",
            }
        )
    else:
        total = int(trust_kpis.get("sensors_total") or 0)
        if total:
            recs.append(
                {
                    "title": "Fiabilité des capteurs",
                    "body": "Tous les capteurs supervisés fonctionnent normalement.",
                    "priority": "ok",
                    "icon": "fa-circle-check",
                    "action_label": "Voir les capteurs",
                    "action_anchor": "#section-sensors",
                }
            )

    return recs[:5]


def _build_activity(alerts_overview: dict, energy: dict, limit: int = 8) -> list:
    items = []
    for it in (alerts_overview.get("items") or [])[:limit]:
        created = it.get("created_at")
        items.append(
            {
                "time": created.strftime("%H:%M") if created else "—",
                "date": created.strftime("%d/%m") if created else "",
                "title": it.get("message") or it.get("kind_label") or "Événement",
                "subtitle": f"{it.get('room_name') or '—'} · {it.get('kind_label') or ''}",
                "kind": it.get("kind"),
            }
        )

    if not items:
        generated = energy.get("generated_at")
        if generated:
            items.append(
                {
                    "time": "—",
                    "date": "",
                    "title": "Supervision active",
                    "subtitle": "Aucun événement récent à signaler",
                    "kind": "info",
                }
            )
    return items


def _kpi_card(key: str, title: str, icon: str, score: int, hint: str, metrics: list) -> dict:
    return {
        "key": key,
        "title": title,
        "icon": icon,
        "score": score,
        "status_label": _score_status_label(score),
        "hint": hint,
        "metrics": metrics,
        "trend": None,
    }


def _build_alerts_list(open_items: list, limit: int = 20) -> list:
    alerts = []
    for it in open_items[:limit]:
        created = it.get("created_at")
        alerts.append(
            {
                "id": it.get("id"),
                "kind": it.get("kind"),
                "kind_label": it.get("kind_label") or "Alerte",
                "kind_icon": it.get("kind_icon") or "fa-bell",
                "severity": it.get("severity") or "medium",
                "status": it.get("status") or "open",
                "status_label": it.get("status_label") or "Ouverte",
                "message": it.get("message") or "—",
                "room_name": it.get("room_name") or "—",
                "floor_label": it.get("floor_label") or "—",
                "time_label": created.strftime("%d/%m %H:%M") if created else "—",
                "recommendation": it.get("recommendation") or it.get("impact") or "",
            }
        )
    return alerts


def _room_status_level(temp, humidity, co2, occupied, at_risk) -> str:
    if at_risk:
        return "danger"
    if co2 is not None and co2 > CO2_MAX:
        return "danger"
    if temp is not None and (temp < COMFORT_TEMP_MIN - 2 or temp > COMFORT_TEMP_MAX + 2):
        return "watch"
    if humidity is not None and (humidity < HUMIDITY_MIN or humidity > HUMIDITY_MAX):
        return "watch"
    if occupied is None and temp is None and co2 is None:
        return "unknown"
    return "ok"


def _room_status_label(level: str) -> str:
    return {
        "ok": "Normal",
        "watch": "Surveillance",
        "danger": "Attention",
        "unknown": "Sans données",
    }.get(level, "—")


def _latest_sensor_value(room, sensor_type):
    sensor = next(
        (
            s
            for s in room.sensors.all()
            if s.sensor_type == sensor_type and s.status == "active"
        ),
        None,
    )
    if not sensor:
        return None
    latest = sensor.data.order_by("-timestamp").first()
    if not latest or latest.normalized_value is None:
        return None
    return float(latest.normalized_value)


def _rooms_summary(building_id: int, energy: dict) -> list:
    risk_ids = {
        r.get("room_id") for r in (energy.get("rooms_at_risk") or []) if r.get("room_id")
    }
    rooms = (
        Room.objects.filter(floor__building_id=building_id)
        .select_related("floor")
        .prefetch_related("sensors")
        .order_by("floor__number", "name")
    )
    rows = []
    for room in rooms:
        temp = _latest_sensor_value(room, "temperature")
        humidity = _latest_sensor_value(room, "humidity")
        co2 = _latest_sensor_value(room, "co2")
        motion_val = _latest_sensor_value(room, "motion")
        occupied = None
        if motion_val is not None:
            occupied = int(motion_val) == 1

        at_risk = room.id in risk_ids
        level = _room_status_level(temp, humidity, co2, occupied, at_risk)
        rows.append(
            {
                "id": room.id,
                "name": room.name,
                "type": room.type,
                "floor": room.floor.number,
                "floor_label": f"Étage {room.floor.number}",
                "temperature": round(temp, 1) if temp is not None else None,
                "humidity": round(humidity, 1) if humidity is not None else None,
                "co2": int(round(co2)) if co2 is not None else None,
                "occupied": occupied,
                "occupied_label": (
                    "Occupée"
                    if occupied
                    else "Vide"
                    if occupied is not None
                    else "N/A"
                ),
                "status_level": level,
                "status_label": _room_status_label(level),
                "at_risk": at_risk,
            }
        )
    return rows


def _building_meta(building) -> dict:
    if not building:
        return {}
    floors = building.floors.count()
    rooms = Room.objects.filter(floor__building_id=building.id).count()
    sensors = Sensor.objects.filter(room__floor__building_id=building.id).count()
    return {
        "address": building.address,
        "floors_count": floors,
        "rooms_count": rooms,
        "sensors_count": sensors,
    }


def get_client_buildings_portfolio(buildings) -> list:
    """Résumé léger pour la vue portfolio client."""
    portfolio = []
    for building in buildings:
        health = get_building_health_overview(building_id=building.id)
        alerts = get_alerts_overview(building_id=building.id)
        live = _building_live_metrics(building.id)
        open_items = [
            it
            for it in alerts.get("items") or []
            if it.get("status") in ("open", "live")
        ]
        level = health.get("level") or "ok"
        portfolio.append(
            {
                "id": building.id,
                "name": building.name,
                "address": building.address,
                "health_score": health.get("overall_score"),
                "status_level": level,
                "status_label": {
                    "ok": "Opérationnel",
                    "watch": "Surveillance",
                    "danger": "Attention requise",
                }.get(level, "—"),
                "open_alerts": len(open_items),
                "temperature": live.get("temperature"),
                "co2": live.get("co2"),
                "occupancy_pct": live.get("occupancy_pct"),
                "rooms_count": Room.objects.filter(floor__building_id=building.id).count(),
            }
        )
    return portfolio


def _health_dimensions_cards(health: dict) -> list:
    dims = health.get("dimensions") or {}
    cards = []
    for key, dim in dims.items():
        cards.append(
            {
                "key": key,
                "label": dim.get("label") or key,
                "score": dim.get("score") or 0,
                "icon": dim.get("icon") or "fa-circle",
                "hint": dim.get("hint") or "",
            }
        )
    return cards

def get_client_dashboard_data(building_id: int, period_days: int = 7, building=None) -> dict:
    """Prépare tout le contexte dashboard pour un bâtiment client."""
    period_days = max(1, min(int(period_days or 7), 90))
    chart_hours = 24 if period_days <= 1 else min(period_days * 24, 720)

    health = get_building_health_overview(building_id=building_id)
    energy = get_energy_overview(building_id=building_id)
    trust = get_trust_overview(building_id=building_id)
    alerts_overview = get_alerts_overview(building_id=building_id)

    dims = health.get("dimensions") or {}
    trust_kpis = trust.get("kpis") or {}
    energy_kpis = energy.get("kpis") or {}
    live = _building_live_metrics(building_id)
    temp_series = _temperature_series(building_id, hours=chart_hours)
    co2_series = _co2_series(building_id, hours=chart_hours)
    humidity_series = _humidity_series(building_id, hours=chart_hours)
    rooms = _rooms_summary(building_id, energy)

    generated = energy.get("generated_at")
    last_update_seconds = None
    if generated:
        try:
            from django.utils.dateparse import parse_datetime

            dt = parse_datetime(generated)
            if dt:
                if timezone.is_naive(dt):
                    dt = timezone.make_aware(dt)
                last_update_seconds = max(
                    0, int((timezone.now() - dt).total_seconds())
                )
        except (TypeError, ValueError):
            last_update_seconds = None

    open_items = [
        it for it in alerts_overview.get("items") or []
        if it.get("status") in ("open", "live")
    ]

    air = dims.get("air", {})
    comfort = dims.get("comfort", {})
    energy_dim = dims.get("energy", {})
    occupation = dims.get("occupation", {})
    sensors_dim = dims.get("sensors", {})

    co2_status = "Normal"
    if live.get("co2") is not None:
        co2_status = "Élevé" if live["co2"] > CO2_MAX else "Normal"

    humidity_status = "Normal"
    if live.get("humidity") is not None:
        h = live["humidity"]
        if h < HUMIDITY_MIN or h > HUMIDITY_MAX:
            humidity_status = "Hors zone"

    kpi_cards = [
        _kpi_card(
            "air",
            "Qualité de l'air",
            "fa-wind",
            int(air.get("score") or 0),
            air.get("hint") or "",
            [
                {"label": "CO₂", "value": f"{live['co2']} ppm" if live.get("co2") else "N/A", "status": co2_status},
            ],
        ),
        _kpi_card(
            "comfort",
            "Confort",
            "fa-temperature-half",
            int(comfort.get("score") or 0),
            comfort.get("hint") or "",
            [
                {
                    "label": "Température",
                    "value": f"{live['temperature']} °C" if live.get("temperature") else "N/A",
                    "status": "",
                },
                {
                    "label": "Humidité",
                    "value": f"{live['humidity']} %" if live.get("humidity") else "N/A",
                    "status": humidity_status,
                },
            ],
        ),
        _kpi_card(
            "energy",
            "Énergie",
            "fa-bolt",
            int(energy_dim.get("score") or 0),
            energy_dim.get("hint") or "",
            [
                {"label": "Efficacité", "value": _score_status_label(int(energy_dim.get("score") or 0)), "status": ""},
                {
                    "label": "Pièces à risque",
                    "value": str(energy_kpis.get("rooms_at_risk") or 0),
                    "status": "",
                },
            ],
        ),
        _kpi_card(
            "occupation",
            "Occupation",
            "fa-users",
            int(occupation.get("score") or 0),
            occupation.get("hint") or "",
            [
                {
                    "label": "Occupées",
                    "value": f"{live['occupancy_pct']} %" if live.get("occupancy_pct") is not None else "N/A",
                    "status": "",
                },
                {
                    "label": "Vides",
                    "value": f"{100 - live['occupancy_pct']} %" if live.get("occupancy_pct") is not None else "N/A",
                    "status": "",
                },
            ],
        ),
        _kpi_card(
            "sensors",
            "Fiabilité capteurs",
            "fa-microchip",
            int(sensors_dim.get("score") or 0),
            sensors_dim.get("hint") or "",
            [
                {
                    "label": "En ligne",
                    "value": f"{trust_kpis.get('reliable', 0)} / {trust_kpis.get('sensors_total', 0)}",
                    "status": "",
                },
                {
                    "label": "Hors service",
                    "value": str(trust_kpis.get("offline") or 0),
                    "status": "",
                },
            ],
        ),
    ]

    level = health.get("level") or "ok"
    status_label = {
        "ok": "Opérationnel",
        "watch": "Surveillance",
        "danger": "Attention requise",
    }.get(level, "—")

    ui_state = "healthy"
    if not live.get("has_live") and not trust_kpis.get("sensors_total"):
        ui_state = "empty"
    elif level == "danger" or int((health.get("kpis") or {}).get("open_alerts") or 0) > 2:
        ui_state = "critical"
    elif level == "watch" or energy_kpis.get("rooms_at_risk"):
        ui_state = "warning"

    occ_pct = live.get("occupancy_pct")
    empty_pct = (100 - occ_pct) if occ_pct is not None else None

    return {
        "period_days": period_days,
        "header": {
            "status_label": status_label,
            "status_level": level,
            "last_update_seconds": last_update_seconds,
            "last_update_label": _format_relative_seconds(last_update_seconds),
        },
        "health": {
            "score": health.get("overall_score"),
            "label": health.get("level_label"),
            "status_label": status_label,
            "summary": _overall_summary(health),
            "level": level,
            "dimensions": _health_dimensions_cards(health),
        },
        "building_meta": _building_meta(building),
        "rooms": rooms,
        "alerts_list": _build_alerts_list(open_items),
        "alerts_kpis": alerts_overview.get("kpis") or {},
        "kpi_cards": kpi_cards,
        "action_cards": _build_action_cards(open_items, energy, building_id),
        "live": live,
        "charts": {
            "temperature": temp_series,
            "co2": co2_series,
            "humidity": humidity_series,
            "occupancy": {
                "occupied_pct": occ_pct,
                "empty_pct": empty_pct,
                "occupied_rooms": live.get("occupied_rooms"),
                "empty_rooms": live.get("empty_rooms"),
                "total_motion_rooms": live.get("motion_rooms"),
            },
        },
        "energy_insights": {
            "score": int(energy_dim.get("score") or energy_kpis.get("energy_score") or 0),
            "score_label": _score_status_label(int(energy_dim.get("score") or 0)),
            "rooms_at_risk": int(energy_kpis.get("rooms_at_risk") or 0),
            "optimization_count": int(energy_kpis.get("rooms_at_risk") or 0),
            "rooms_at_risk_list": (energy.get("rooms_at_risk") or [])[:8],
            "message": health.get("energy_tip") or (
                "Aucun gaspillage énergétique live détecté."
                if not energy_kpis.get("rooms_at_risk")
                else None
            ),
        },
        "recommendations": _build_recommendations(open_items, energy, trust, health),
        "sensor_health": {
            "online": int(trust_kpis.get("reliable") or 0),
            "warning": int(trust_kpis.get("suspect") or 0) + int(trust_kpis.get("unknown") or 0),
            "offline": int(trust_kpis.get("offline") or 0),
            "reliability_pct": int(trust_kpis.get("health_score") or 100),
            "groups": _sensor_groups(trust),
            "total": int(trust_kpis.get("sensors_total") or 0),
        },
        "activity": _build_activity(alerts_overview, energy),
        "open_alerts_count": len(open_items),
        "ui_state": ui_state,
        "has_data": bool(trust_kpis.get("sensors_total") or live.get("has_live")),
    }
