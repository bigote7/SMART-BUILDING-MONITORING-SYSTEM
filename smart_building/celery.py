import os

from celery import Celery
from celery.schedules import crontab


os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smart_building.settings")

app = Celery("smart_building")

app.config_from_object("django.conf:settings", namespace="CELERY")

app.autodiscover_tasks()


app.conf.beat_schedule = {
    "train-ml-models-every-week": {
        "task": "ml_engine.tasks.train_ml_models_task",
        "schedule": crontab(day_of_week="sunday", hour=2, minute=0),
    },

    "train-forecasting-models-every-week": {
        "task": "ml_engine.tasks.train_forecasting_models_task",
        "schedule": crontab(day_of_week="sunday", hour=3, minute=0),
    },
}