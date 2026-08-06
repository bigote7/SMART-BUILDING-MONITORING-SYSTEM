"""
Mesure les alertes métier évitées grâce au filtre Trust (critère §7.7).

Usage:
  python manage.py measure_trust_alerts
  python manage.py measure_trust_alerts --hours 48
  python manage.py measure_trust_alerts --seed-first --reset
"""
from __future__ import annotations

from django.core.management.base import BaseCommand

from ml_engine.trust_metrics import get_alerts_avoidance_metrics


class Command(BaseCommand):
    help = "Métrique alertes évitées (Trust gate) — axe 1 acceptation"

    def add_arguments(self, parser):
        parser.add_argument("--hours", type=int, default=24)
        parser.add_argument(
            "--seed-first",
            action="store_true",
            help="Lance seed_trust_demo avant la mesure",
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Avec --seed-first : reset données",
        )

    def handle(self, *args, **options):
        if options["seed_first"]:
            from django.core.management import call_command

            call_command(
                "seed_trust_demo",
                reset=options["reset"],
                verbosity=1,
            )

        m = get_alerts_avoidance_metrics(hours=options["hours"])
        self.stdout.write(self.style.SUCCESS("=== Alertes évitées (Trust) ==="))
        self.stdout.write(f"Fenêtre           : {m['hours']} h")
        self.stdout.write(f"Évaluations Trust : {m['total_scored']}")
        self.stdout.write(f"Agents bloqués    : {m['alerts_avoided']}")
        self.stdout.write(
            self.style.SUCCESS(f"Proportion évitée : {m['avoided_pct']}%")
        )
        self.stdout.write(
            f"Couverture T/H/CO2 : {m['core_sensors_scored']}/{m['core_sensors_total']} "
            f"({m['core_coverage_pct']}%)"
        )
        if m["by_type"]:
            self.stdout.write("Par type :")
            for st, d in sorted(m["by_type"].items()):
                self.stdout.write(
                    f"  {st:12s} skipped={d['skipped']:3d}/{d['total']:3d} "
                    f"({d['avoided_pct']}%)"
                )
        self.stdout.write(f"Formule : {m['formula']}")
