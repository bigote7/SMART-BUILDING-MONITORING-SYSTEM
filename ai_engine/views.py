# ai_engine/views.py
from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import redirect

from building.models import Building

from .energy_service import get_energy_overview


def operator_required(view_func):
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("accounts:operator_login")
        if getattr(request.user, "role", None) != "operator":
            return redirect("accounts:operator_login")
        return view_func(request, *args, **kwargs)

    return wrapper


@login_required
@operator_required
def energy_overview_api(request):
    allowed_ids = list(
        Building.objects.filter(operators=request.user)
        .values_list("id", flat=True)
        .distinct()
    )

    building_id = request.GET.get("building_id")
    if building_id is not None:
        try:
            building_id = int(building_id)
        except (TypeError, ValueError):
            return JsonResponse(
                {"error": "building_id invalide"},
                status=400,
            )
        if building_id not in allowed_ids:
            return JsonResponse({"error": "Accès refusé"}, status=403)
        data = get_energy_overview(building_id=building_id)
    else:
        data = get_energy_overview(building_ids=allowed_ids)

    return JsonResponse(data)


@login_required
@operator_required
def energy_model_api(request):
    """
    Carte d'identité du modèle d'anticipation servi (axe 3).

    Expose la comparaison baselines / multi-tâches / séquentiel afin que le
    choix du champion soit vérifiable depuis l'interface.
    """
    try:
        from ml_engine.energy_waste import load_meta
        from ml_engine.energy_waste_service import get_model_info
    except Exception:
        return JsonResponse({"available": False, "reason": "Module indisponible"})

    info = get_model_info()
    meta = load_meta()
    info["comparison"] = meta.get("comparison") or {}
    info["dataset"] = meta.get("dataset") or {}
    info["split"] = meta.get("split") or {}
    info["temp_threshold"] = meta.get("temp_threshold")
    info["history"] = _registry_history()
    return JsonResponse(info)


def _registry_history(limit=10):
    """Derniers entraînements enregistrés, pour tracer l'évolution du modèle."""
    try:
        from ml_engine.models import EnergyWasteModelRegistry
    except Exception:
        return []

    rows = EnergyWasteModelRegistry.objects.all()[:limit]
    return [
        {
            "id": row.pk,
            "kind": row.kind,
            "kind_label": row.get_kind_display(),
            "source": row.source,
            "is_active": row.is_active,
            "f1": row.f1,
            "f1_onset": row.f1_onset,
            "pr_auc": row.pr_auc,
            "temp_mae": row.temp_mae,
            "occ_mae": row.occ_mae,
            "lead_mean_minutes": row.lead_mean_minutes,
            "anticipated_pct": row.anticipated_pct,
            "horizon_minutes": row.horizon_minutes,
            "trained_at": row.trained_at.isoformat(),
        }
        for row in rows
    ]
