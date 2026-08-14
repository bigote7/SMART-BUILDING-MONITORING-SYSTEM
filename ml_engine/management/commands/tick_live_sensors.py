"""
Injecte des mesures fraîches pour les capteurs sans flux MQTT récent.

Usage :
  py -3.11 manage.py tick_live_sensors
  py -3.11 manage.py tick_live_sensors --max-age 60
"""
from django.core.management.base import BaseCommand

from ml_engine.live_ticks import tick_live_sensors


class Command(BaseCommand):
    help = "Ticks live démo : met à jour Dernière MAJ des capteurs inactifs"

    def add_arguments(self, parser):
        parser.add_argument(
            "--max-age",
            type=int,
            default=90,
            help="Ignore les capteurs déjà mis à jour depuis N secondes (défaut 90)",
        )

    def handle(self, *args, **options):
        stats = tick_live_sensors(max_age_seconds=options["max_age"])
        self.stdout.write(
            self.style.SUCCESS(
                f"OK — {stats['created']} mesure(s) créée(s), "
                f"{stats['skipped_fresh']} déjà frais / {stats['sensors']} capteurs"
            )
        )
