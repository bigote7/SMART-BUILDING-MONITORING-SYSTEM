"""
Axe 3 — Balayage d'anticipation : crée les alertes préventives de gaspillage.

À planifier toutes les 10–15 min (Celery beat ou tâche système).

Exemples :
  py -3.11 manage.py anticipate_energy_waste --dry-run
  py -3.11 manage.py anticipate_energy_waste --min-proba 0.7
  py -3.11 manage.py anticipate_energy_waste --building-id 3
"""
from django.core.management.base import BaseCommand

from ai_engine.energy_anticipation import MIN_ALERT_PROBA, run_energy_anticipation


class Command(BaseCommand):
    help = "Crée les alertes préventives de gaspillage énergétique (axe 3)"

    def add_arguments(self, parser):
        parser.add_argument("--building-id", type=int, default=None)
        parser.add_argument(
            "--min-proba",
            type=float,
            default=MIN_ALERT_PROBA,
            help=f"Probabilité minimale pour alerter (défaut {MIN_ALERT_PROBA})",
        )
        parser.add_argument(
            "--cooldown",
            type=int,
            default=None,
            help="Minutes entre deux alertes préventives pour une même pièce",
        )
        parser.add_argument(
            "--dry-run",
            action="store_true",
            help="Affiche ce qui serait créé sans écrire en base",
        )

    def handle(self, *args, **options):
        summary = run_energy_anticipation(
            building_id=options["building_id"],
            min_proba=options["min_proba"],
            cooldown_minutes=options["cooldown"],
            dry_run=options["dry_run"],
        )

        if not summary["model_available"]:
            self.stdout.write(
                self.style.ERROR(
                    "Aucun modèle d'anticipation chargé — lancer d'abord "
                    "`manage.py train_energy_waste`"
                )
            )
            return

        for alert in summary["alerts"]:
            self.stdout.write(
                f"  • {alert['building_name']} / {alert['room_name']} : "
                f"{alert['message']}"
            )

        verb = "à créer" if summary["dry_run"] else "créées"
        self.stdout.write(
            self.style.SUCCESS(
                f"{summary['rooms_scanned']} pièce(s) examinée(s), "
                f"{summary['alerts_created']} alerte(s) {verb}"
            )
        )
        self.stdout.write(
            "Exclusions — "
            f"Trust : {summary['skipped_trust']}, "
            f"sous le seuil : {summary['skipped_below_threshold']}, "
            f"gaspillage déjà constaté : {summary['skipped_already_wasting']}, "
            f"cooldown : {summary['skipped_cooldown']}, "
            f"données insuffisantes : {summary['skipped_no_prediction']}"
        )
