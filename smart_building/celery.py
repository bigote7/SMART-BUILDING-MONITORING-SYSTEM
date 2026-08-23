import os
from datetime import timedelta

from celery import Celery
from celery.schedules import crontab


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smart_building.settings")

app = Celery("smart_building")

app.config_from_object("django.conf:settings", namespace="CELERY")

app.autodiscover_tasks()


app.conf.beat_schedule = {
    # Mesures fraîches (Dernière MAJ) si MQTT/simulateurs absents
    "tick-live-sensors-every-2-min": {
        "task": "ml_engine.tasks.tick_live_sensors_task",
        "schedule": timedelta(minutes=2),
    },
    # Cycle live opérateur : le système continue sans relance manuelle
    "refresh-trust-scores-every-10-min": {
        "task": "ml_engine.tasks.refresh_trust_scores_task",
        "schedule": timedelta(minutes=10),
    },
    "anticipate-energy-waste-every-15-min": {
        "task": "ml_engine.tasks.anticipate_energy_waste_task",
        "schedule": timedelta(minutes=15),
    },
    "refresh-occupancy-profiles-every-15-min": {
        "task": "ml_engine.tasks.refresh_occupancy_profiles_task",
        "schedule": timedelta(minutes=15),
    },
    "snapshot-kpis-every-10-min": {
        "task": "ml_engine.tasks.snapshot_kpis_task",
        "schedule": timedelta(minutes=10),
    },
    # Entraînement lourd — hors horaires de démo
    "train-ml-models-every-week": {
        "task": "ml_engine.tasks.train_ml_models_task",
        "schedule": crontab(day_of_week="sunday", hour=2, minute=0),
    },
    "train-forecasting-models-every-week": {
        "task": "ml_engine.tasks.train_forecasting_models_task",
        "schedule": crontab(day_of_week="sunday", hour=3, minute=0),
    },
}