from celery import shared_task

from ml_engine.ml.training import (
    train_all_sensor_models,
    train_all_forecasting_models,
)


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