from django.core.management.base import BaseCommand

from ml_engine.ml.training import train_all_sensor_models


class Command(BaseCommand):
    help = "Train One-Class SVM anomaly models for active sensors"

    def handle(self, *args, **options):
        self.stdout.write("Début entraînement ML des capteurs...")
        train_all_sensor_models()
        self.stdout.write(self.style.SUCCESS("Entraînement ML terminé."))