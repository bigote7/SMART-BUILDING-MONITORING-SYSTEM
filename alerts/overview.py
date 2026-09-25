"""Vue unifiée des alertes / priorités opérateur."""
from __future__ import annotations

from datetime import timedelta

from django.db import models
from django.db.models import Q
from django.utils import timezone

from .models import Alert
from .recommendations import (
    KIND_ICONS,
    KIND_LABELS,
    impact_message,
    recommend_action,
    ui_kind_from_alert,
)

_SEVERITY_RANK = {"high": 0, "medium": 1, "low": 2}


def _apply_building(qs, building_id=None, building_ids=None):
    if building_id is not None:
        return qs.filter(sensor__room__floor__building_id=building_id)
    if building_ids is not None:
        return qs.filter(sensor__room__floor__building_id__in=building_ids)
    return qs


def _base_item(**kwargs):
    kind = kwargs.get("kind") or "other"
    rec = kwargs.get("recommendation") or recommend_action(
        kind=kind,
        trust_status=kwargs.get("trust_status"),
        category=kwargs.get("category"),
        agent_name=kwargs.get("agent_name"),
    )
    impact = kwargs.get("impact") or impact_message(
        kind=kind,
        category=kwargs.get("category"),
        severity=kwargs.get("severity"),
        agent_name=kwargs.get("agent_name"),
    )
    building_id = kwargs.get("building_id")
    return {
        "id": kwargs.get("id"),
        "alert_pk": kwargs.get("alert_pk"),
        "source": kwargs.get("source", "alert"),
        "kind": kind,
        "kind_label": KIND_LABELS.get(kind, "Autre"),
        "kind_icon": KIND_ICONS.get(kind, "fa-bell"),
        "severity": kwargs.get("severity") or "medium",
        "status": kwargs.get("status") or "open",
        "status_label": kwargs.get("status_label")
        or {"open": "Ouverte", "resolved": "Résolue", "live": "En direct"}.get(
            kwargs.get("status") or "open", "Ouverte"
        ),
        "message": kwargs.get("message") or "",
        "recommendation": rec,
        "impact": impact,
        "created_at": kwargs.get("created_at"),
        "building_id": building_id,
        "building_name": kwargs.get("building_name") or "—",
        "floor_number": kwargs.get("floor_number"),
        "floor_label": (
            f"Étage {kwargs['floor_number']}"
            if kwargs.get("floor_number") is not None
            else "—"
        ),
        "room_id": kwargs.get("room_id"),
        "room_name": kwargs.get("room_name") or "—",
        "sensor_code": kwargs.get("sensor_code") or "—",
        "agent_name": kwargs.get("agent_name") or "",
        "trust_status": kwargs.get("trust_status"),
        "room_url": (
            f"/dashbord/operator/rooms/{kwargs['room_id']}/"
            if kwargs.get("room_id")
            else "/building/operator/buildings/"
        ),
        "energy_url": (
            f"/building/operator/energy/?building_id={building_id}"
            if building_id
            else "/building/operator/energy/"
        ),
        "trust_url": (
            f"/building/operator/trust/?building_id={building_id}"
            if building_id
            else "/building/operator/trust/"
        ),
    }


def _items_from_alerts(building_id=None, building_ids=None, since=None):
    qs = Alert.objects.select_related(
        "sensor",
        "sensor__room",
        "sensor__room__floor",
        "sensor__room__floor__building",
    )
    qs = _apply_building(qs, building_id, building_ids)
    qs = qs.filter(Q(created_at__gte=since) | Q(status="open")).order_by("-created_at")[:300]

    items = []
    forecast_rooms = set()
    for alert in qs:
        room = alert.sensor.room
        floor = room.floor
        kind = ui_kind_from_alert(alert.category, alert.agent_name)
        if kind == "energy_forecast" and alert.status == "open":
            forecast_rooms.add(room.id)
        items.append(
            _base_item(
                id=f"alert-{alert.id}",
                alert_pk=alert.id,
                source="alert",
                kind=kind,
                severity=alert.severity,
                status=alert.status,
                category=alert.category,
                agent_name=alert.agent_name,
                message=alert.message,
                created_at=alert.created_at,
                building_id=floor.building_id,
                building_name=floor.building.name,
                floor_number=floor.number,
                room_id=room.id,
                room_name=room.name,
                sensor_code=alert.sensor.sensor_code,
            )
        )
    return items, forecast_rooms


def _items_from_trust(building_id=None, building_ids=None):
    from ml_engine.trust_overview import get_trust_overview

    overview = (
        get_trust_overview(building_id=building_id)
        if building_id is not None
        else get_trust_overview(building_ids=building_ids)
    )
    items = []
    for row in overview.get("sensors") or []:
        st = row.get("trust_status")
        if st not in ("suspect", "offline"):
            continue
        items.append(
            _base_item(
                id=f"trust-{row.get('sensor_id')}",
                source="trust",
                kind="trust",
                severity="high" if st == "offline" else "medium",
                status="live",
                trust_status=st,
                message=(
                    f"Capteur {row.get('sensor_code')} "
                    f"({row.get('sensor_type_label')}) : {row.get('trust_status_label')}"
                    + (
                        f" — {', '.join(row.get('trust_reasons') or [])}"
                        if row.get("trust_reasons")
                        else ""
                    )
                ),
                recommendation=row.get("action_hint")
                or recommend_action(kind="trust", trust_status=st),
                created_at=row.get("updated_at") or timezone.now(),
                building_id=row.get("building_id"),
                building_name=row.get("building_name"),
                floor_number=row.get("floor_number"),
                room_id=row.get("room_id"),
                room_name=row.get("room_name"),
                sensor_code=row.get("sensor_code"),
            )
        )
    return items, overview.get("kpis") or {}


def _items_from_predictions(building_id=None, building_ids=None, skip_rooms=None):
    from ai_engine.energy_service import get_energy_overview

    skip_rooms = skip_rooms or set()
    overview = (
        get_energy_overview(building_id=building_id)
        if building_id is not None
        else get_energy_overview(building_ids=building_ids)
    )
    items = []
    for room in overview.get("predicted_waste_rooms") or []:
        rid = room.get("room_id")
        if rid in skip_rooms:
            continue
        if room.get("alert_id") or room.get("at_risk_now"):
            continue
        proba = room.get("waste_proba")
        temp_pred = room.get("temp_pred")
        horizon = room.get("horizon_minutes") or 120
        msg = room.get("message") or (
            f"Risque anticipé (~{horizon} min)"
            + (f" : proba {float(proba):.0%}" if proba is not None else "")
            + (f", T prévue {temp_pred}°C" if temp_pred is not None else "")
        )
        items.append(
            _base_item(
                id=f"pred-{rid}",
                source="prediction",
                kind="energy_forecast",
                severity=room.get("severity") or "medium",
                status="live",
                agent_name="EnergyForecastAgent",
                message=msg,
                created_at=timezone.now(),
                building_id=room.get("building_id"),
                building_name=room.get("building_name"),
                floor_number=room.get("floor_number"),
                room_id=rid,
                room_name=room.get("room_name"),
            )
        )
    return items, overview.get("kpis") or {}


def get_alerts_overview(building_id=None, building_ids=None):
    now = timezone.now()
    since_24h = now - timedelta(hours=24)

    alert_items, forecast_rooms = _items_from_alerts(
        building_id=building_id, building_ids=building_ids, since=since_24h
    )
    trust_items, trust_kpis = _items_from_trust(
        building_id=building_id, building_ids=building_ids
    )
    pred_items, energy_kpis = _items_from_predictions(
        building_id=building_id,
        building_ids=building_ids,
        skip_rooms=forecast_rooms,
    )

    items = alert_items + trust_items + pred_items
    items.sort(
        key=lambda it: (
            0 if it["status"] in ("open", "live") else 1,
            _SEVERITY_RANK.get(it["severity"], 9),
            -(it["created_at"].timestamp() if it.get("created_at") else 0),
        )
    )

    def _count(pred):
        return sum(1 for it in items if pred(it))

    openish = lambda it: it["status"] in ("open", "live")
    kpis = {
        "open_total": _count(openish),
        "energy": _count(
            lambda it: openish(it)
            and it["kind"] in ("energy_detected", "energy_forecast")
        ),
        "trust": _count(lambda it: openish(it) and it["kind"] == "trust"),
        "predicted": _count(lambda it: openish(it) and it["kind"] == "energy_forecast"),
        "alerts_24h": _count(
            lambda it: it["source"] == "alert"
            and it.get("created_at")
            and it["created_at"] >= since_24h
        ),
        "occupancy": _count(lambda it: openish(it) and it["kind"] == "occupancy"),
        "high": _count(lambda it: openish(it) and it["severity"] == "high"),
        "trust_issues": int(trust_kpis.get("priority_count") or trust_kpis.get("suspect", 0) + trust_kpis.get("offline", 0)),
        "energy_open": int(energy_kpis.get("open_alerts") or 0),
    }

    # --- MTTR (Mean Time To Resolve) ---
    from .models import AlertIntervention
    from django.db.models import Avg, Min, Max

    def _mttr(hours):
        since = now - timedelta(hours=hours)
        qs = AlertIntervention.objects.filter(resolved_at__gte=since)
        if building_id is not None:
            qs = qs.filter(alert__sensor__room__floor__building_id=building_id)
        elif building_ids is not None:
            qs = qs.filter(alert__sensor__room__floor__building_id__in=building_ids)
        agg = qs.aggregate(
            avg=Avg("response_time_seconds"),
            fastest=Min("response_time_seconds"),
            slowest=Max("response_time_seconds"),
            count=models.Count("id"),
        )
        avg_s = agg["avg"]
        return {
            "mttr_minutes": round(avg_s / 60, 1) if avg_s else None,
            "fastest_minutes": round(agg["fastest"] / 60, 1) if agg["fastest"] else None,
            "slowest_minutes": round(agg["slowest"] / 60, 1) if agg["slowest"] else None,
            "resolved_count": agg["count"] or 0,
        }

    mttr_24h = _mttr(24)
    mttr_7d = _mttr(168)

    kpis["mttr_24h"] = mttr_24h["mttr_minutes"]
    kpis["mttr_7d"] = mttr_7d["mttr_minutes"]
    kpis["fastest_resolution"] = mttr_24h["fastest_minutes"]
    kpis["slowest_resolution"] = mttr_24h["slowest_minutes"]
    kpis["resolved_24h"] = mttr_24h["resolved_count"]
    kpis["resolved_7d"] = mttr_7d["resolved_count"]

    return {
        "generated_at": now,
        "kpis": kpis,
        "items": items,
        "kinds": [
            {"key": key, "label": label}
            for key, label in KIND_LABELS.items()
        ],
    }
