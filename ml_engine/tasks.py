from celery import shared_task

from ml_engine.ml.training import train_all_sensor_models


@shared_task
def train_ml_models_task():
    trained_count = train_all_sensor_models()

    return {
        "status": "success",
        "trained_models": trained_count,
    }