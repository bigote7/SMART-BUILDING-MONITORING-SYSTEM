from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.db.models import Count
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.http import require_POST

from ai_engine.energy_service import get_energy_overview
from alerts.models import Alert
from alerts.overview import get_alerts_overview
from ml_engine.trust_overview import get_trust_overview
from sensors.models import Sensor

from .client_dashboard_service import get_client_buildings_portfolio, get_client_dashboard_data
from .health_service import get_building_health_overview

from .models import Building, Floor, Room


def _ensure_fresh_live_data(force: bool = False):
    """Secours si Celery Beat n'injecte pas de mesures fraîches."""
    try:
        from ml_engine.live_ticks import maybe_refresh_live_data

        return maybe_refresh_live_data(force=force)
    except Exception:
        return {"ran": False, "error": True}


from accounts.decorators import client_required, operator_required


def _format_duration(seconds):
    if seconds is None:
        return "—"
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} s"
    minutes = seconds // 60
    if minutes < 60:
        return f"{minutes} min"
    hours = minutes // 60
    rest = minutes % 60
    return f"{hours} h {rest} min" if rest else f"{hours} h"


def _building_status(
    open_alerts, critical_alerts, rooms_at_risk, trust_issues=0
):
    # trust_issues est ignoré : le pill Healthy/Surveillance est métier uniquement.
    if critical_alerts > 0 or rooms_at_risk >= 2:
        return "critical"
    if open_alerts > 0 or rooms_at_risk > 0:
        return "watch"
    return "healthy"


def _alerts_energy_health(open_alerts, rooms_at_risk):
    return max(0, min(100, 100 - (open_alerts * 8) - (rooms_at_risk * 12)))


def _empty_trust_counts():
    return {"reliable": 0, "suspect": 0, "offline": 0, "unknown": 0}


def _trust_health_from_counts(counts):
    """Même pondération que la page capteurs / Fiabilité."""
    total = (
        counts.get("reliable", 0)
        + counts.get("suspect", 0)
        + counts.get("offline", 0)
        + counts.get("unknown", 0)
    )
    if not total:
        return 100
    return round(
        (
            100 * counts.get("reliable", 0)
            + 55 * counts.get("suspect", 0)
            + 40 * counts.get("unknown", 0)
            + 10 * counts.get("offline", 0)
        )
        / total
    )


def _trust_issues_from_counts(counts):
    return counts.get("suspect", 0) + counts.get("offline", 0)


def _merge_trust_counts(count_list):
    merged = _empty_trust_counts()
    for counts in count_list:
        for key in merged:
            merged[key] += counts.get(key, 0)
    return merged


def _trust_counts_by_room(room_ids):
    """Agrège les SensorTrustSnapshot des capteurs actifs, par pièce."""
    by_room = {rid: _empty_trust_counts() for rid in room_ids}
    if not room_ids:
        return by_room

    from sensors.models import Sensor

    rows = Sensor.objects.filter(
        room_id__in=room_ids, status="active"
    ).values_list("room_id", "trust_snapshot__status")

    for room_id, status in rows:
        bucket = by_room.setdefault(room_id, _empty_trust_counts())
        if status in bucket:
            bucket[status] += 1
        else:
            bucket["unknown"] += 1
    return by_room


def _building_health(open_alerts, rooms_at_risk, trust_counts=None):
    """Santé métier : alertes ouvertes + pièces à risque énergie."""
    return _alerts_energy_health(open_alerts, rooms_at_risk)


def _operator_buildings_list(user):
    return list(
        Building.objects.filter(operators=user).distinct().order_by("name")
    )


def _resolve_building_selection(request, buildings):
    """Retourne (selected_building_id, selected_building) depuis GET."""
    building_ids = [b.id for b in buildings]
    selected_building_id = request.GET.get("building_id")
    selected_building = None
    if selected_building_id:
        try:
            selected_building_id = int(selected_building_id)
        except (TypeError, ValueError):
            selected_building_id = None
        if selected_building_id in building_ids:
            selected_building = next(
                (b for b in buildings if b.id == selected_building_id), None
            )
        else:
            selected_building_id = None
    return selected_building_id, selected_building


@login_required
@operator_required
def operator_buildings(request):
    buildings_qs = (
        Building.objects.filter(operators=request.user)
        .annotate(
            floors_count=Count("floors", distinct=True),
            rooms_count=Count("floors__rooms", distinct=True),
            sensors_count=Count("floors__rooms__sensors", distinct=True),
        )
        .order_by("name")
    )
    buildings = list(buildings_qs)
    building_ids = [b.id for b in buildings]

    open_map = {}
    critical_map = {}
    if building_ids:
        open_rows = (
            Alert.objects.filter(
                status="open",
                sensor__room__floor__building_id__in=building_ids,
            )
            .values("sensor__room__floor__building_id")
            .annotate(c=Count("id"))
        )
        open_map = {
            row["sensor__room__floor__building_id"]: row["c"] for row in open_rows
        }

        critical_rows = (
            Alert.objects.filter(
                status="open",
                severity="high",
                sensor__room__floor__building_id__in=building_ids,
            )
            .values("sensor__room__floor__building_id")
            .annotate(c=Count("id"))
        )
        critical_map = {
            row["sensor__room__floor__building_id"]: row["c"] for row in critical_rows
        }

    risk_by_building = {}
    if building_ids:
        energy_overview = get_energy_overview(building_ids=building_ids)
        for room in energy_overview.get("rooms_at_risk", []):
            bid = room.get("building_id")
            if bid is not None:
                risk_by_building[bid] = risk_by_building.get(bid, 0) + 1

    room_scope = list(
        Room.objects.filter(floor__building_id__in=building_ids).values_list(
            "id", "floor__building_id"
        )
    )
    trust_by_room = _trust_counts_by_room([rid for rid, _bid in room_scope])
    trust_by_building = {}
    for rid, bid in room_scope:
        trust_by_building.setdefault(bid, []).append(trust_by_room.get(rid, _empty_trust_counts()))
    trust_by_building = {
        bid: _merge_trust_counts(chunks) for bid, chunks in trust_by_building.items()
    }

    recent_qs = (
        Alert.objects.filter(sensor__room__floor__building_id__in=building_ids)
        .select_related(
            "sensor",
            "sensor__room",
            "sensor__room__floor",
            "sensor__room__floor__building",
        )
        .order_by("-created_at")[:20]
        if building_ids
        else Alert.objects.none()
    )

    building_cards = []
    total_floors = 0
    total_rooms = 0
    total_sensors = 0
    total_open = 0
    total_risk = 0

    for b in buildings:
        floors_count = int(getattr(b, "floors_count", 0) or 0)
        rooms_count = int(getattr(b, "rooms_count", 0) or 0)
        sensors_count = int(getattr(b, "sensors_count", 0) or 0)
        open_alerts = int(open_map.get(b.id, 0))
        critical_alerts = int(critical_map.get(b.id, 0))
        rooms_at_risk = int(risk_by_building.get(b.id, 0))
        trust_counts = trust_by_building.get(b.id, _empty_trust_counts())
        trust_issues = _trust_issues_from_counts(trust_counts)
        health = _building_health(open_alerts, rooms_at_risk)
        status = _building_status(open_alerts, critical_alerts, rooms_at_risk)

        total_floors += floors_count
        total_rooms += rooms_count
        total_sensors += sensors_count
        total_open += open_alerts
        total_risk += rooms_at_risk

        building_cards.append(
            {
                "id": b.id,
                "name": b.name,
                "address": b.address or "",
                "created_by": b.created_by.username if b.created_by_id else "",
                "floors_count": floors_count,
                "rooms_count": rooms_count,
                "sensors_count": sensors_count,
                "open_alerts": open_alerts,
                "critical_alerts": critical_alerts,
                "rooms_at_risk": rooms_at_risk,
                "trust_issues": trust_issues,
                "health": health,
                "status": status,
                "floors_url": f"/building/operator/buildings/{b.id}/floors/",
                "energy_url": f"/building/operator/energy/?building_id={b.id}",
                "trust_url": f"/building/operator/trust/?building_id={b.id}",
                "health_url": f"/building/operator/health/?building_id={b.id}",
                "report_url": f"/building/operator/report/?building_id={b.id}",
            }
        )

    buildings_count = len(building_cards)
    avg_health = (
        round(sum(c["health"] for c in building_cards) / buildings_count)
        if buildings_count
        else 100
    )

    priority_actions = []
    if building_ids:
        alerts_overview = get_alerts_overview(building_ids=building_ids)
        for it in alerts_overview.get("items") or []:
            if it.get("status") not in ("open", "live"):
                continue
            priority_actions.append(it)
            if len(priority_actions) >= 3:
                break

    timeline = [
        {
            "id": a.id,
            "created_at": a.created_at.isoformat(),
            "message": a.message,
            "severity": a.severity,
            "status": a.status,
            "category": a.category,
            "room_name": a.sensor.room.name,
            "building_name": a.sensor.room.floor.building.name,
            "building_id": a.sensor.room.floor.building_id,
            "sensor_code": a.sensor.sensor_code,
        }
        for a in recent_qs
    ]

    dashboard = {
        "generated_at": timezone.now().isoformat(),
        "kpis": {
            "buildings": buildings_count,
            "floors": total_floors,
            "rooms": total_rooms,
            "sensors": total_sensors,
            "open_alerts": total_open,
            "rooms_at_risk": total_risk,
            "health": avg_health,
        },
        "buildings": building_cards,
        "timeline": timeline,
    }

    return render(
        request,
        "building/operator_buildings.html",
        {
            "buildings": buildings,
            "building_cards": building_cards,
            "dashboard": dashboard,
            "kpis": dashboard["kpis"],
            "priority_actions": priority_actions,
        },
    )


@login_required
@operator_required
def operator_energy(request):
    _ensure_fresh_live_data()
    buildings = list(
        Building.objects.filter(operators=request.user).distinct().order_by("name")
    )
    building_ids = [b.id for b in buildings]

    selected_building_id = request.GET.get("building_id")
    selected_building = None
    if selected_building_id:
        try:
            selected_building_id = int(selected_building_id)
        except (TypeError, ValueError):
            selected_building_id = None
        if selected_building_id in building_ids:
            selected_building = next(
                (b for b in buildings if b.id == selected_building_id), None
            )
        else:
            selected_building_id = None

    if not building_ids:
        overview = {
            "kpis": {
                "open_alerts": 0,
                "alerts_24h": 0,
                "alerts_7d": 0,
                "rooms_at_risk": 0,
                "predicted_waste": 0,
                "trust_blocked": 0,
                "rooms_monitored": 0,
                "rooms_ok": 0,
                "energy_score": 100,
                "energy_level": "high",
                "energy_level_label": "Élevé",
            },
            "rooms_at_risk": [],
            "predicted_waste_rooms": [],
            "rooms_monitored": [],
            "anticipation": {"model_available": False},
            "recent_alerts": [],
            "top_rooms_7d": [],
            "rules": {},
            "generated_at": None,
        }
    elif selected_building_id:
        overview = get_energy_overview(building_id=selected_building_id)
    else:
        overview = get_energy_overview(building_ids=building_ids)

    for key in ("rooms_at_risk", "predicted_waste_rooms", "rooms_monitored"):
        for room in overview.get(key, []):
            room["empty_for_label"] = _format_duration(room.get("empty_for_seconds"))

    return render(request, "building/operator_energy.html", {
        "buildings": buildings,
        "selected_building": selected_building,
        "selected_building_id": selected_building_id,
        "overview": overview,
    })


@login_required
@operator_required
def operator_trust(request):
    """Dashboard fiabilité / Trust Score des capteurs."""
    _ensure_fresh_live_data()
    buildings = list(
        Building.objects.filter(operators=request.user).distinct().order_by("name")
    )
    building_ids = [b.id for b in buildings]

    selected_building_id = request.GET.get("building_id")
    selected_building = None
    if selected_building_id:
        try:
            selected_building_id = int(selected_building_id)
        except (TypeError, ValueError):
            selected_building_id = None
        if selected_building_id in building_ids:
            selected_building = next(
                (b for b in buildings if b.id == selected_building_id), None
            )
        else:
            selected_building_id = None

    if not building_ids:
        overview = {
            "kpis": {
                "sensors_total": 0,
                "reliable": 0,
                "suspect": 0,
                "offline": 0,
                "unknown": 0,
                "avg_score": None,
                "health_score": 100,
                "reliable_pct": 0,
                "issue_pct": 0,
                "energy_issues": 0,
                "core_issues": 0,
                "agents_skipped_24h": 0,
                "alerts_avoided_pct": 0,
                "alerts_scored_24h": 0,
                "core_coverage_pct": 0,
                "core_scored": 0,
                "core_total": 0,
                "v2_scored": 0,
                "v2_agree_pct": None,
                "v2_disagree": 0,
                "priority_count": 0,
                "bar": {"reliable": 0, "suspect": 0, "offline": 0, "unknown": 0},
            },
            "sensors": [],
            "priority_sensors": [],
            "generated_at": timezone.now(),
            "legend": [],
        }
    elif selected_building_id:
        overview = get_trust_overview(building_id=selected_building_id)
    else:
        overview = get_trust_overview(building_ids=building_ids)

    return render(request, "building/operator_trust.html", {
        "buildings": buildings,
        "selected_building": selected_building,
        "selected_building_id": selected_building_id,
        "overview": overview,
    })


@login_required
@operator_required
def operator_alerts(request):
    """Page unique des alertes / priorités opérateur."""
    _ensure_fresh_live_data()
    buildings = list(
        Building.objects.filter(operators=request.user).distinct().order_by("name")
    )
    building_ids = [b.id for b in buildings]

    selected_building_id = request.GET.get("building_id")
    selected_building = None
    if selected_building_id:
        try:
            selected_building_id = int(selected_building_id)
        except (TypeError, ValueError):
            selected_building_id = None
        if selected_building_id in building_ids:
            selected_building = next(
                (b for b in buildings if b.id == selected_building_id), None
            )
        else:
            selected_building_id = None

    if not building_ids:
        overview = {
            "kpis": {
                "open_total": 0,
                "energy": 0,
                "trust": 0,
                "predicted": 0,
                "alerts_24h": 0,
                "occupancy": 0,
                "high": 0,
            },
            "items": [],
            "kinds": [],
            "generated_at": timezone.now(),
        }
    elif selected_building_id:
        overview = get_alerts_overview(building_id=selected_building_id)
    else:
        overview = get_alerts_overview(building_ids=building_ids)

    return render(request, "building/operator_alerts.html", {
        "buildings": buildings,
        "selected_building": selected_building,
        "selected_building_id": selected_building_id,
        "overview": overview,
    })


@login_required
@operator_required
@require_POST
def operator_refresh_live(request):
    """Force un tick live + recalcul Trust, puis recharge la page d'origine."""
    stats = _ensure_fresh_live_data(force=True)
    created = 0
    if isinstance(stats, dict) and stats.get("tick"):
        created = int(stats["tick"].get("created") or 0)
    messages.success(
        request,
        f"Données rafraîchies ({created} nouvelle(s) mesure(s)). "
        "Les scores de fiabilité ont été recalculés.",
    )
    next_url = (request.POST.get("next") or "").strip()
    # Sécurité basique : rester sur le site opérateur
    if next_url.startswith("/building/operator/") or next_url.startswith(
        "/dashbord/operator/"
    ):
        return redirect(next_url)
    return redirect("building:operator_trust")


@login_required
@operator_required
@require_POST
def operator_resolve_alert(request, alert_id):
    """Acquitte une alerte persistée (status=open) appartenant à l'opérateur."""
    building_ids = list(
        Building.objects.filter(operators=request.user).values_list("id", flat=True)
    )
    alert = get_object_or_404(
        Alert.objects.select_related("sensor__room__floor__building"),
        pk=alert_id,
        sensor__room__floor__building_id__in=building_ids,
    )
    if alert.status == "open":
        note = (request.POST.get("note") or "").strip()
        alert.resolve(user=request.user, note=note)
        messages.success(
            request,
            "Alerte prise en charge. La condition reste surveillée jusqu’au retour à la normale.",
        )
    else:
        messages.info(request, "Cette alerte est déjà résolue.")

    building_id = request.POST.get("building_id") or request.GET.get("building_id")
    next_page = (request.POST.get("next") or "").strip()
    room_id = request.POST.get("room_id")
    if next_page == "energy":
        url = reverse("building:operator_energy")
        if building_id:
            try:
                int(building_id)
                url = f"{url}?building_id={building_id}"
            except (TypeError, ValueError):
                pass
    elif next_page == "room" and room_id:
        try:
            url = reverse("sensors:operator_room_detail", args=[int(room_id)])
        except (TypeError, ValueError):
            url = reverse("building:operator_alerts")
    else:
        url = reverse("building:operator_alerts")
        if building_id:
            try:
                int(building_id)
                url = f"{url}?building_id={building_id}"
            except (TypeError, ValueError):
                pass
    return redirect(url)


@login_required
@operator_required
def api_interventions(request):
    """Renvoie les 50 dernières interventions en JSON."""
    from alerts.models import AlertIntervention

    qs = AlertIntervention.objects.select_related(
        "alert", "alert__sensor", "alert__sensor__room", "operator",
    ).order_by("-resolved_at")[:50]

    items = []
    for it in qs:
        items.append({
            "id": it.id,
            "alert_id": it.alert_id,
            "alert_message": it.alert.message[:120],
            "alert_severity": it.alert.severity,
            "alert_category": it.alert.category,
            "room_name": it.alert.sensor.room.name if it.alert.sensor.room else "—",
            "operator": it.operator.username if it.operator else "—",
            "resolved_at": it.resolved_at.strftime("%d/%m/%Y %H:%M"),
            "response_minutes": it.response_time_minutes,
            "note": it.note or "",
        })

    return JsonResponse({"interventions": items})


@login_required
@operator_required
def api_kpi_history(request):
    """Renvoie l'historique KPI en JSON pour les graphiques Chart.js."""
    from datetime import timedelta as td

    from ml_engine.models import KPISnapshot

    hours = min(int(request.GET.get("hours", 24)), 720)
    since = timezone.now() - td(hours=hours)
    qs = KPISnapshot.objects.filter(recorded_at__gte=since).order_by("recorded_at")

    data = {
        "labels": [],
        "trust_health": [],
        "trust_avg": [],
        "trust_reliable_pct": [],
        "energy_score": [],
        "energy_rooms_at_risk": [],
        "energy_predicted_waste": [],
        "alerts_open": [],
        "alerts_high": [],
        "mttr": [],
    }
    for s in qs:
        data["labels"].append(s.recorded_at.strftime("%d/%m %H:%M"))
        data["trust_health"].append(s.trust_health_score)
        data["trust_avg"].append(s.trust_avg_score)
        data["trust_reliable_pct"].append(s.trust_reliable_pct)
        data["energy_score"].append(s.energy_score)
        data["energy_rooms_at_risk"].append(s.energy_rooms_at_risk)
        data["energy_predicted_waste"].append(s.energy_predicted_waste)
        data["alerts_open"].append(s.alerts_open_total)
        data["alerts_high"].append(s.alerts_high)
        data["mttr"].append(s.mttr_minutes)

    return JsonResponse(data)


@login_required
@operator_required
def operator_floors(request, building_id):
    building = get_object_or_404(
        Building.objects.filter(operators=request.user).distinct(),
        id=building_id
    )

    floors_qs = (
        Floor.objects.filter(building=building)
        .annotate(
            rooms_count=Count("rooms", distinct=True),
            sensors_count=Count("rooms__sensors", distinct=True),
        )
        .order_by("number")
    )
    floors = list(floors_qs)
    floor_ids = [f.id for f in floors]

    open_map = {}
    critical_map = {}
    if floor_ids:
        open_rows = (
            Alert.objects.filter(
                status="open",
                sensor__room__floor_id__in=floor_ids,
            )
            .values("sensor__room__floor_id")
            .annotate(c=Count("id"))
        )
        open_map = {row["sensor__room__floor_id"]: row["c"] for row in open_rows}

        critical_rows = (
            Alert.objects.filter(
                status="open",
                severity="high",
                sensor__room__floor_id__in=floor_ids,
            )
            .values("sensor__room__floor_id")
            .annotate(c=Count("id"))
        )
        critical_map = {
            row["sensor__room__floor_id"]: row["c"] for row in critical_rows
        }

    risk_by_floor = {}
    energy_overview = get_energy_overview(building_id=building.id)
    floor_by_number = {f.number: f.id for f in floors}
    for room in energy_overview.get("rooms_at_risk", []):
        fid = floor_by_number.get(room.get("floor_number"))
        if fid is not None:
            risk_by_floor[fid] = risk_by_floor.get(fid, 0) + 1

    room_scope = list(
        Room.objects.filter(floor_id__in=floor_ids).values_list("id", "floor_id")
    )
    trust_by_room = _trust_counts_by_room([rid for rid, _fid in room_scope])
    trust_by_floor = {}
    for rid, fid in room_scope:
        trust_by_floor.setdefault(fid, []).append(
            trust_by_room.get(rid, _empty_trust_counts())
        )
    trust_by_floor = {
        fid: _merge_trust_counts(chunks) for fid, chunks in trust_by_floor.items()
    }

    floor_cards = []
    total_rooms = 0
    total_sensors = 0
    total_open = 0
    total_risk = 0

    for f in floors:
        rooms_count = int(getattr(f, "rooms_count", 0) or 0)
        sensors_count = int(getattr(f, "sensors_count", 0) or 0)
        open_alerts = int(open_map.get(f.id, 0))
        critical_alerts = int(critical_map.get(f.id, 0))
        rooms_at_risk = int(risk_by_floor.get(f.id, 0))
        trust_counts = trust_by_floor.get(f.id, _empty_trust_counts())
        trust_issues = _trust_issues_from_counts(trust_counts)
        health = _building_health(open_alerts, rooms_at_risk)
        status = _building_status(open_alerts, critical_alerts, rooms_at_risk)

        total_rooms += rooms_count
        total_sensors += sensors_count
        total_open += open_alerts
        total_risk += rooms_at_risk

        floor_cards.append(
            {
                "id": f.id,
                "number": f.number,
                "rooms_count": rooms_count,
                "sensors_count": sensors_count,
                "open_alerts": open_alerts,
                "critical_alerts": critical_alerts,
                "rooms_at_risk": rooms_at_risk,
                "trust_issues": trust_issues,
                "health": health,
                "status": status,
                "rooms_url": f"/building/operator/floors/{f.id}/rooms/",
            }
        )

    floors_count = len(floor_cards)
    avg_health = (
        round(sum(c["health"] for c in floor_cards) / floors_count)
        if floors_count
        else 100
    )

    dashboard = {
        "generated_at": timezone.now().isoformat(),
        "building": {
            "id": building.id,
            "name": building.name,
            "address": building.address or "",
        },
        "kpis": {
            "floors": floors_count,
            "rooms": total_rooms,
            "sensors": total_sensors,
            "open_alerts": total_open,
            "rooms_at_risk": total_risk,
            "health": avg_health,
        },
        "floors": floor_cards,
        "energy_url": f"/building/operator/energy/?building_id={building.id}",
    }

    return render(
        request,
        "building/operator_floors.html",
        {
            "building": building,
            "floors": floors,
            "floor_cards": floor_cards,
            "dashboard": dashboard,
            "kpis": dashboard["kpis"],
        },
    )


@login_required
@operator_required
def operator_rooms(request, floor_id):
    floor = get_object_or_404(
        Floor.objects.select_related("building")
        .filter(building__operators=request.user)
        .distinct(),
        id=floor_id
    )
    building = floor.building

    rooms_qs = (
        Room.objects.filter(floor=floor)
        .annotate(sensors_count=Count("sensors", distinct=True))
        .order_by("name")
    )
    rooms = list(rooms_qs)
    room_ids = [r.id for r in rooms]

    open_map = {}
    critical_map = {}
    if room_ids:
        open_rows = (
            Alert.objects.filter(status="open", sensor__room_id__in=room_ids)
            .values("sensor__room_id")
            .annotate(c=Count("id"))
        )
        open_map = {row["sensor__room_id"]: row["c"] for row in open_rows}

        critical_rows = (
            Alert.objects.filter(
                status="open",
                severity="high",
                sensor__room_id__in=room_ids,
            )
            .values("sensor__room_id")
            .annotate(c=Count("id"))
        )
        critical_map = {row["sensor__room_id"]: row["c"] for row in critical_rows}

    risk_room_ids = set()
    temp_by_room = {}
    energy_overview = get_energy_overview(building_id=building.id)
    for item in energy_overview.get("rooms_at_risk", []):
        if item.get("floor_number") == floor.number:
            rid = item.get("room_id")
            if rid is not None:
                risk_room_ids.add(rid)
                if item.get("temperature") is not None:
                    temp_by_room[rid] = item["temperature"]

    # Latest temperature for rooms not already in energy risk payload
    from sensors.models import SensorData

    if room_ids:
        try:
            temp_sensors = (
                SensorData.objects.filter(
                    sensor__room_id__in=room_ids,
                    sensor__sensor_type="temperature",
                )
                .select_related("sensor")
                .order_by("sensor__room_id", "-timestamp")
                .distinct("sensor__room_id")
            )
            for sd in temp_sensors:
                rid = sd.sensor.room_id
                if rid not in temp_by_room:
                    temp_by_room[rid] = sd.normalized_value
        except Exception:
            for room in rooms:
                if room.id in temp_by_room:
                    continue
                latest = (
                    SensorData.objects.filter(
                        sensor__room_id=room.id,
                        sensor__sensor_type="temperature",
                    )
                    .order_by("-timestamp")
                    .first()
                )
                if latest:
                    temp_by_room[room.id] = latest.normalized_value

    trust_by_room = _trust_counts_by_room(room_ids)

    room_cards = []
    total_sensors = 0
    total_open = 0
    total_risk = 0
    room_types = set()

    for room in rooms:
        sensors_count = int(getattr(room, "sensors_count", 0) or 0)
        open_alerts = int(open_map.get(room.id, 0))
        critical_alerts = int(critical_map.get(room.id, 0))
        at_risk = room.id in risk_room_ids
        rooms_at_risk = 1 if at_risk else 0
        trust_counts = trust_by_room.get(room.id, _empty_trust_counts())
        trust_issues = _trust_issues_from_counts(trust_counts)
        health = _building_health(open_alerts, rooms_at_risk)
        status = _building_status(open_alerts, critical_alerts, rooms_at_risk)
        room_type = room.type or "—"
        room_types.add(room_type)

        total_sensors += sensors_count
        total_open += open_alerts
        total_risk += rooms_at_risk

        room_cards.append(
            {
                "id": room.id,
                "name": room.name,
                "type": room_type,
                "sensors_count": sensors_count,
                "open_alerts": open_alerts,
                "critical_alerts": critical_alerts,
                "at_risk": at_risk,
                "trust_issues": trust_issues,
                "temperature": temp_by_room.get(room.id),
                "health": health,
                "status": status,
                "detail_url": f"/dashbord/operator/rooms/{room.id}/",
            }
        )

    rooms_count = len(room_cards)
    avg_health = (
        round(sum(c["health"] for c in room_cards) / rooms_count)
        if rooms_count
        else 100
    )

    dashboard = {
        "generated_at": timezone.now().isoformat(),
        "building": {
            "id": building.id,
            "name": building.name,
            "address": building.address or "",
        },
        "floor": {
            "id": floor.id,
            "number": floor.number,
        },
        "kpis": {
            "rooms": rooms_count,
            "sensors": total_sensors,
            "open_alerts": total_open,
            "rooms_at_risk": total_risk,
            "health": avg_health,
        },
        "room_types": sorted(room_types),
        "rooms": room_cards,
        "floors_url": f"/building/operator/buildings/{building.id}/floors/",
        "energy_url": f"/building/operator/energy/?building_id={building.id}",
    }

    return render(
        request,
        "building/operator_rooms.html",
        {
            "building": building,
            "floor": floor,
            "rooms": rooms,
            "room_cards": room_cards,
            "dashboard": dashboard,
            "kpis": dashboard["kpis"],
        },
    )


@login_required
@operator_required
def operator_health(request):
    buildings = _operator_buildings_list(request.user)
    building_ids = [b.id for b in buildings]
    selected_building_id, selected_building = _resolve_building_selection(
        request, buildings
    )

    if not building_ids:
        health = {
            "overall_score": 100,
            "level": "ok",
            "level_label": "Bon état",
            "dimensions": {},
            "top_issues": [],
            "kpis": {},
            "energy_tip": None,
        }
    elif selected_building_id:
        health = get_building_health_overview(building_id=selected_building_id)
    else:
        health = get_building_health_overview(building_ids=building_ids)

    return render(
        request,
        "building/operator_health.html",
        {
            "buildings": buildings,
            "selected_building": selected_building,
            "selected_building_id": selected_building_id,
            "health": health,
        },
    )


@login_required
@operator_required
def operator_report(request):
    from datetime import timedelta
    from alerts.models import AlertIntervention

    buildings = _operator_buildings_list(request.user)
    building_ids = [b.id for b in buildings]
    selected_building_id, selected_building = _resolve_building_selection(
        request, buildings
    )

    days = request.GET.get("days", "7")
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 7
    days = max(1, min(days, 90))
    since = timezone.now() - timedelta(days=days)

    client_view = request.GET.get("view") == "client"
    if client_view and request.user.role == "client":
        return redirect("building:client_report")

    if not building_ids:
        health = get_building_health_overview(building_ids=[])
        alerts_overview = {"kpis": {}, "items": []}
        interventions_count = 0
    elif selected_building_id:
        health = get_building_health_overview(building_id=selected_building_id)
        alerts_overview = get_alerts_overview(building_id=selected_building_id)
        interventions_qs = AlertIntervention.objects.filter(
            resolved_at__gte=since,
            alert__sensor__room__floor__building_id=selected_building_id,
        )
    else:
        health = get_building_health_overview(building_ids=building_ids)
        alerts_overview = get_alerts_overview(building_ids=building_ids)
        interventions_qs = AlertIntervention.objects.filter(
            resolved_at__gte=since,
            alert__sensor__room__floor__building_id__in=building_ids,
        )

    interventions_count = interventions_qs.count() if building_ids else 0

    template = (
        "building/client_report.html"
        if client_view
        else "building/operator_report.html"
    )

    return render(
        request,
        template,
        {
            "buildings": buildings,
            "selected_building": selected_building,
            "selected_building_id": selected_building_id,
            "health": health,
            "alerts_overview": alerts_overview,
            "days": days,
            "since": since,
            "interventions_count": interventions_count,
            "client_view": client_view,
            "generated_at": timezone.now(),
        },
    )


@login_required
@operator_required
def operator_setup(request):
    buildings = _operator_buildings_list(request.user)
    rows = []

    for b in buildings:
        floors_count = b.floors.count()
        rooms_count = Room.objects.filter(floor__building=b).count()
        sensors_count = Sensor.objects.filter(
            room__floor__building=b, status="active"
        ).count()
        operators_count = b.operators.filter(role="operator").count()
        steps = [
            {
                "key": "building",
                "label": "Bâtiment enregistré",
                "done": True,
                "detail": b.name,
            },
            {
                "key": "floors",
                "label": "Étages configurés",
                "done": floors_count > 0,
                "detail": f"{floors_count} étage(s)",
                "url": reverse("building:operator_floors", args=[b.id]),
            },
            {
                "key": "rooms",
                "label": "Pièces instrumentées",
                "done": rooms_count > 0,
                "detail": f"{rooms_count} pièce(s)",
                "url": (
                    reverse("building:operator_floors", args=[b.id])
                    if floors_count
                    else None
                ),
            },
            {
                "key": "sensors",
                "label": "Capteurs actifs",
                "done": sensors_count > 0,
                "detail": f"{sensors_count} capteur(s)",
                "url": "/admin/sensors/sensor/",
            },
            {
                "key": "operators",
                "label": "Opérateur assigné",
                "done": operators_count > 0,
                "detail": f"{operators_count} opérateur(s)",
                "url": "/admin/building/building/{}/change/".format(b.id),
            },
        ]
        all_done = all(s["done"] for s in steps)
        rows.append(
            {
                "building": b,
                "steps": steps,
                "status": "active" if all_done else "setup",
                "status_label": (
                    "Monitoring actif" if all_done else "Configuration en cours"
                ),
                "health_url": f"/building/operator/health/?building_id={b.id}",
                "report_url": f"/building/operator/report/?building_id={b.id}",
            }
        )

    return render(
        request,
        "building/operator_setup.html",
        {"buildings": buildings, "setup_rows": rows},
    )


def _client_buildings_list(user):
    return list(
        Building.objects.filter(clients=user).distinct().order_by("name")
    )


@login_required
@client_required
def client_dashboard(request):
    """Dashboard client — vue décisionnelle pour responsable de bureau."""
    buildings = _client_buildings_list(request.user)
    selected_building_id, selected_building = _resolve_building_selection(
        request, buildings
    )

    period_days = request.GET.get("days", "7")
    try:
        period_days = int(period_days)
    except (TypeError, ValueError):
        period_days = 7
    period_days = max(1, min(period_days, 90))

    dashboard = None
    portfolio = get_client_buildings_portfolio(buildings) if buildings else []
    if selected_building_id:
        dashboard = get_client_dashboard_data(
            selected_building_id,
            period_days=period_days,
            building=selected_building,
        )
    elif not buildings:
        dashboard = {
            "ui_state": "empty",
            "has_data": False,
            "health": {"score": None, "label": "—", "summary": ""},
        }

    if buildings and not selected_building_id:
        selected_building = buildings[0]
        selected_building_id = selected_building.id
        dashboard = get_client_dashboard_data(
            selected_building_id,
            period_days=period_days,
            building=selected_building,
        )

    report_url = (
        reverse("building:client_report")
        + f"?building_id={selected_building_id}&days={period_days}"
        if selected_building_id
        else reverse("building:client_report") + f"?days={period_days}"
    )

    return render(
        request,
        "building/client_dashboard.html",
        {
            "buildings": buildings,
            "selected_building": selected_building,
            "selected_building_id": selected_building_id,
            "dashboard": dashboard,
            "portfolio": portfolio,
            "period_days": period_days,
            "report_url": report_url,
            "client_user": request.user,
        },
    )


@login_required
@client_required
def client_report(request):
    from datetime import timedelta
    from alerts.models import AlertIntervention

    buildings = _client_buildings_list(request.user)
    building_ids = [b.id for b in buildings]
    selected_building_id, selected_building = _resolve_building_selection(
        request, buildings
    )

    days = request.GET.get("days", "7")
    try:
        days = int(days)
    except (TypeError, ValueError):
        days = 7
    days = max(1, min(days, 90))
    since = timezone.now() - timedelta(days=days)

    if not building_ids:
        health = get_building_health_overview(building_ids=[])
        alerts_overview = {"kpis": {}, "items": []}
        interventions_count = 0
    elif selected_building_id:
        health = get_building_health_overview(building_id=selected_building_id)
        alerts_overview = get_alerts_overview(building_id=selected_building_id)
        interventions_qs = AlertIntervention.objects.filter(
            resolved_at__gte=since,
            alert__sensor__room__floor__building_id=selected_building_id,
        )
    else:
        selected_building = buildings[0]
        selected_building_id = selected_building.id
        health = get_building_health_overview(building_id=selected_building_id)
        alerts_overview = get_alerts_overview(building_id=selected_building_id)
        interventions_qs = AlertIntervention.objects.filter(
            resolved_at__gte=since,
            alert__sensor__room__floor__building_id=selected_building_id,
        )

    interventions_count = interventions_qs.count() if building_ids else 0

    return render(
        request,
        "building/client_report.html",
        {
            "buildings": buildings,
            "selected_building": selected_building,
            "selected_building_id": selected_building_id,
            "health": health,
            "alerts_overview": alerts_overview,
            "days": days,
            "since": since,
            "interventions_count": interventions_count,
            "generated_at": timezone.now(),
        },
    )
