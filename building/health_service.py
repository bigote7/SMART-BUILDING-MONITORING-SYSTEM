"""Building Health Score — agrégat métier (distinct du Trust Score capteur)."""
from __future__ import annotations

from ai_engine.energy_service import get_energy_overview
from alerts.overview import get_alerts_overview
from ml_engine.trust_overview import get_trust_overview


def _clamp_score(value: float) -> int:
    return max(0, min(100, round(value)))


def _score_from_open(open_count: int, penalty: int = 10) -> int:
    return _clamp_score(100 - open_count * penalty)


def get_building_health_overview(building_id=None, building_ids=None):
    """
    Calcule les scores santé bâtiment depuis les overviews existants.
    Pas de nouveau ML — réutilise énergie, trust, alertes.
    """
    if building_id is not None:
        energy = get_energy_overview(building_id=building_id)
        trust = get_trust_overview(building_id=building_id)
        alerts = get_alerts_overview(building_id=building_id)
    else:
        energy = get_energy_overview(building_ids=building_ids)
        trust = get_trust_overview(building_ids=building_ids)
        alerts = get_alerts_overview(building_ids=building_ids)

    energy_kpis = energy.get("kpis") or {}
    trust_kpis = trust.get("kpis") or {}
    alert_kpis = alerts.get("kpis") or {}

    energy_score = int(energy_kpis.get("energy_score") or 100)
    sensors_score = int(trust_kpis.get("health_score") or 100)

    open_items = [
        it for it in alerts.get("items") or []
        if it.get("status") in ("open", "live")
    ]
    air_open = sum(
        1 for it in open_items if it.get("kind") == "air"
    )
    comfort_open = sum(
        1 for it in open_items if it.get("kind") == "comfort"
    )
    occupancy_open = int(alert_kpis.get("occupancy") or 0)

    air_score = _score_from_open(air_open, 12)
    comfort_score = _score_from_open(comfort_open, 10)
    occupation_score = _score_from_open(occupancy_open, 15)

    dimensions = {
        "air": {
            "label": "Qualité de l'air",
            "score": air_score,
            "icon": "fa-wind",
            "hint": f"{air_open} alerte(s) air ouverte(s)" if air_open else "Aucune alerte air active",
        },
        "comfort": {
            "label": "Confort",
            "score": comfort_score,
            "icon": "fa-temperature-half",
            "hint": f"{comfort_open} alerte(s) confort" if comfort_open else "Confort stable",
        },
        "energy": {
            "label": "Énergie",
            "score": energy_score,
            "icon": "fa-bolt",
            "hint": (
                f"{energy_kpis.get('rooms_at_risk', 0)} pièce(s) à risque"
                if energy_kpis.get("rooms_at_risk")
                else "Pas de gaspillage live"
            ),
        },
        "occupation": {
            "label": "Occupation",
            "score": occupation_score,
            "icon": "fa-users",
            "hint": (
                f"{occupancy_open} alerte(s) occupation"
                if occupancy_open
                else "Occupation normale"
            ),
        },
        "sensors": {
            "label": "Fiabilité capteurs",
            "score": sensors_score,
            "icon": "fa-heart-pulse",
            "hint": (
                f"{trust_kpis.get('suspect', 0)} suspect(s), "
                f"{trust_kpis.get('offline', 0)} hors service"
            ),
        },
    }

    overall = _clamp_score(
        sum(d["score"] for d in dimensions.values()) / len(dimensions)
    )

    if overall >= 80:
        level, level_label = "ok", "Bon état"
    elif overall >= 55:
        level, level_label = "watch", "Surveillance"
    else:
        level, level_label = "danger", "Attention requise"

    top_issues = []
    for it in open_items[:5]:
        top_issues.append(
            {
                "message": it.get("message"),
                "room_name": it.get("room_name"),
                "severity": it.get("severity"),
                "kind_label": it.get("kind_label"),
                "room_url": it.get("room_url"),
            }
        )

    return {
        "overall_score": overall,
        "level": level,
        "level_label": level_label,
        "dimensions": dimensions,
        "top_issues": top_issues,
        "kpis": {
            "open_alerts": alert_kpis.get("open_total", 0),
            "rooms_at_risk": energy_kpis.get("rooms_at_risk", 0),
            "mttr_24h": alert_kpis.get("mttr_24h"),
            "resolved_24h": alert_kpis.get("resolved_24h", 0),
        },
        "energy_tip": (
            "Opportunité : réduire la consigne HVAC sur les pièces vides à risque."
            if energy_kpis.get("rooms_at_risk")
            else None
        ),
    }
