import logging

from celery import shared_task

from ml_engine.ml.training import (
    train_all_sensor_models,
    train_all_forecasting_models,
)

logger = logging.getLogger(__name__)


@shared_task
def train_ml_models_task():
    trained_count = train_all_sensor_models()

    return {
        "status": "success",
        "trained_models": trained_count,
    }


@shared_task
def train_forecasting_models_task():
    trained_count = train_all_forecasting_models()

    return {
        "status": "success",
        "trained_forecasting_models": trained_count,
    }


@shared_task(soft_time_limit=180, time_limit=240)
def refresh_trust_scores_task():
    """Recalcule le Trust Score de tous les capteurs actifs (toutes les ~10 min)."""
    from ml_engine.trust_service import refresh_trust_for_all_sensors

    stats = refresh_trust_for_all_sensors()
    logger.info("refresh_trust_scores_task: %s", stats)
    return {"status": "success", **stats}


@shared_task(soft_time_limit=180, time_limit=240)
def refresh_occupancy_profiles_task():
    """Recalcule les profils d'occupation jour x heure (toutes les ~15 min)."""
    from ml_engine.occupancy_service import (
        OCCUPANCY_LOOKBACK_DAYS,
        refresh_all_profiles,
    )

    done = refresh_all_profiles(lookback_days=OCCUPANCY_LOOKBACK_DAYS)
    logger.info("refresh_occupancy_profiles_task: %s piece(s)", done)
    return {"status": "success", "profiles_updated": done}


@shared_task(soft_time_limit=120, time_limit=180)
def tick_live_sensors_task():
    """
    Injecte des mesures fraîches (toutes les ~2 min) pour que
    « Dernière MAJ » et la fraîcheur UI restent à jour sans MQTT.
    """
    from ml_engine.live_ticks import tick_live_sensors

    stats = tick_live_sensors(max_age_seconds=90)
    logger.info("tick_live_sensors_task: %s", stats)
    return {"status": "success", **stats}


@shared_task(soft_time_limit=60, time_limit=90)
def snapshot_kpis_task():
    """Persiste un snapshot des KPI agrégés (toutes les ~10 min)."""
    from django.utils import timezone as tz

    from ai_engine.energy_service import get_energy_overview
    from alerts.overview import get_alerts_overview
    from ml_engine.models import KPISnapshot
    from ml_engine.trust_overview import get_trust_overview

    now = tz.now()
    trust = get_trust_overview()
    energy = get_energy_overview()
    alerts = get_alerts_overview()

    tk = trust.get("kpis") or {}
    ek = energy.get("kpis") or {}
    ak = alerts.get("kpis") or {}

    snap = KPISnapshot.objects.create(
        recorded_at=now,
        mttr_minutes=ak.get("mttr_24h"),
        trust_health_score=tk.get("health_score") or 100,
        trust_avg_score=tk.get("avg_score"),
        trust_reliable=tk.get("reliable") or 0,
        trust_suspect=tk.get("suspect") or 0,
        trust_offline=tk.get("offline") or 0,
        trust_sensors_total=tk.get("sensors_total") or 0,
        trust_reliable_pct=tk.get("reliable_pct") or 0,
        trust_alerts_avoided=tk.get("agents_skipped_24h") or 0,
        trust_v2_agree_pct=tk.get("v2_agree_pct"),
        energy_score=ek.get("energy_score") or 100,
        energy_rooms_at_risk=ek.get("rooms_at_risk") or 0,
        energy_predicted_waste=ek.get("predicted_waste") or 0,
        energy_open_alerts=ek.get("open_alerts") or 0,
        energy_trust_blocked=ek.get("trust_blocked") or 0,
        alerts_open_total=ak.get("open_total") or 0,
        alerts_high=ak.get("high") or 0,
        alerts_energy=ak.get("energy") or 0,
        alerts_trust=ak.get("trust") or 0,
    )

    old = now - tz.timedelta(days=30)
    KPISnapshot.objects.filter(recorded_at__lt=old).delete()

    logger.info("snapshot_kpis_task: id=%s trust=%s energy=%s", snap.id, snap.trust_health_score, snap.energy_score)
    return {"status": "success", "snapshot_id": snap.id}


@shared_task(soft_time_limit=240, time_limit=300)
def anticipate_energy_waste_task():
    """Cree les alertes preventives de gaspillage (toutes les ~15 min)."""
    from ai_engine.energy_anticipation import run_energy_anticipation

    summary = run_energy_anticipation()
    logger.info(
        "anticipate_energy_waste_task: scanned=%s created=%s model=%s",
        summary.get("rooms_scanned"),
        summary.get("alerts_created"),
        summary.get("model_available"),
    )
    return {
        "status": "success" if summary.get("model_available") else "no_model",
        "model_available": summary.get("model_available"),
        "rooms_scanned": summary.get("rooms_scanned"),
        "alerts_created": summary.get("alerts_created"),
        "skipped_trust": summary.get("skipped_trust"),
        "skipped_below_threshold": summary.get("skipped_below_threshold"),
        "skipped_already_wasting": summary.get("skipped_already_wasting"),
        "skipped_cooldown": summary.get("skipped_cooldown"),
        "skipped_no_prediction": summary.get("skipped_no_prediction"),
    }