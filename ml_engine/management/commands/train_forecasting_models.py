from django.core.management.base import BaseCommand

from ml_engine.ml.training import train_all_forecasting_models


class Command(BaseCommand):
    help = "Train Linear Regression forecasting models"

    def handle(self, *args, **options):
        self.stdout.write("Début entraînement forecasting...")

        trained_count = train_all_forecasting_models()

        self.stdout.write(
            self.style.SUCCESS(
                f"Entraînement forecasting terminé. Modèles entraînés : {trained_count}"
            )
        )