"""
Peuple SensorData + Trust Score pour démo UI Fiabilité (multi-types T/H/CO2).

Usage:
  python manage.py seed_trust_demo
  python manage.py seed_trust_demo --reset
"""
from __future__ import annotations

import math
from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from ml_engine.trust_service import (
    mark_agents_skipped,
    run_trust_analysis_for_sensor_data,
    should_skip_business_agents,
)
from sensors.models import Sensor, SensorData

UNITS = {
    "temperature": "C",
    "humidity": "%",
    "co2": "ppm",
    "light": "lux",
    "motion": "state",
    "smoke": "ppm",
    "water_flow": "L/min",
}


def _scenario_for(sensor: Sensor) -> str:
    """Scénario démo prioritairement par type (T/H/CO2), puis code."""
    code = (sensor.sensor_code or "").upper()
    st = sensor.sensor_type

    if st == "temperature" or "TEMP" in code:
        return "reliable_temp"
    if st == "humidity" or "HUM" in code:
        return "stuck_hum"
    if st == "co2" or "CO2" in code:
        return "noisy_co2"
    if st == "light" or "LIGHT" in code:
        return "outofrange_light"
    if st == "motion" or "MOTION" in code:
        return "reliable_motion"
    return "reliable_generic"


def _build_values(scenario: str, n: int = 40) -> list[float]:
    idx = list(range(n))
    if scenario == "reliable_temp":
        return [22.0 + 0.35 * math.sin(i / 4) + (0.05 * (i % 3 - 1)) for i in idx]
    if scenario == "stuck_hum":
        stuck_n = min(n, 32)
        vals = [45.0 + 0.4 * math.sin(i / 3) for i in range(n - stuck_n)]
        vals += [48.0] * stuck_n  # humidité figée
        return vals
    if scenario == "noisy_co2":
        vals = [650.0 + 10.0 * math.sin(i / 5) for i in idx]
        vals[-1] = vals[-2] + 220.0  # > 150 ppm
        vals[-3] = vals[-4] + 180.0
        return vals
    if scenario == "outofrange_light":
        vals = [320.0 + 10.0 * math.sin(i / 6) for i in idx]
        vals[-1] = 150000.0
        return vals
    if scenario == "reliable_motion":
        return [0.0 if i % 7 else 1.0 for i in idx]
    if scenario == "reliable_generic":
        return [20.0 + 0.2 * math.sin(i / 5) for i in idx]
    return [20.0] * n


class Command(BaseCommand):
    help = "Seed mesures + Trust Score multi-types (T/H/CO2) pour l'UI Fiabilité"

    def add_arguments(self, parser):
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Supprime les anciennes mesures / trust avant de regenerer",
        )
        parser.add_argument(
            "--points",
            type=int,
            default=40,
            help="Nombre de points historiques par capteur (defaut 40)",
        )

    def handle(self, *args, **options):
        reset = options["reset"]
        n = max(10, options["points"])

        sensors = list(Sensor.objects.select_related("room").order_by("sensor_code"))
        if not sensors:
            self.stderr.write(self.style.ERROR("Aucun capteur en base."))
            return

        if reset:
            SensorData.objects.all().delete()
            self.stdout.write("Anciennes mesures / trust supprimées.")

        now = timezone.now()
        created = 0
        trust_rows = []
        skipped = 0

        for sensor in sensors:
            scenario = _scenario_for(sensor)
            values = _build_values(scenario, n=n)
            unit = UNITS.get(sensor.sensor_type, "")
            last_sd = None

            for i, value in enumerate(values):
                ts = now - timedelta(seconds=5 * (n - 1 - i))
                sd = SensorData.objects.create(
                    sensor=sensor,
                    raw_value=str(value),
                    raw_unit=unit,
                    normalized_value=float(value),
                    normalized_unit=unit,
                    is_imputed=False,
                    imputation_method="",
                )
                SensorData.objects.filter(pk=sd.pk).update(timestamp=ts)
                sd.refresh_from_db()
                last_sd = sd
                created += 1

            trust, trust_result = run_trust_analysis_for_sensor_data(last_sd)
            if should_skip_business_agents(trust):
                mark_agents_skipped(trust_result)
                skipped += 1

            v2 = ""
            if trust.get("v2_status"):
                v2 = f" | V2={trust['v2_status']}"
            trust_rows.append(
                f"  {sensor.sensor_code:12s} {sensor.sensor_type:12s} "
                f"[{scenario:16s}] "
                f"-> V1 {trust['score']:3d} {trust['status']:8s} "
                f"reasons={trust['reasons']}{v2}"
            )

        self.stdout.write(self.style.SUCCESS(f"OK — {created} mesures créées"))
        self.stdout.write(
            self.style.SUCCESS(
                f"Agents bloqués (simulate) : {skipped}/{len(sensors)} "
                f"({100*skipped/len(sensors):.0f}%)"
            )
        )
        self.stdout.write("Trust Score (dernier point) :")
        for line in trust_rows:
            self.stdout.write(line)
        self.stdout.write(
            self.style.SUCCESS(
                "Ouvre http://127.0.0.1:8000/building/operator/trust/ (compte operator)"
            )
        )
