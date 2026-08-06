"""
Injecte des séries réalistes multi-capteurs en base (phase G).

Usage:
  python manage.py seed_realistic_series --room-id 1 --hours 48
  python manage.py seed_realistic_series --hours 72 --reset-room
"""
from __future__ import annotations

from django.core.management.base import BaseCommand
from django.utils import timezone

from building.models import Room
from ml_engine.realistic_data import generate_realistic_room
from sensors.models import Sensor, SensorData

UNITS = {
    "temperature": "C",
    "humidity": "%",
    "co2": "ppm",
    "motion": "state",
}


class Command(BaseCommand):
    help = "Seed series realistes multi-capteurs (inertia + faults)"

    def add_arguments(self, parser):
        parser.add_argument("--room-id", type=int, default=None)
        parser.add_argument("--hours", type=int, default=48)
        parser.add_argument("--step-minutes", type=int, default=5)
        parser.add_argument(
            "--reset-room",
            action="store_true",
            help="Efface les SensorData des capteurs de la piece avant injection",
        )
        parser.add_argument(
            "--waste-now",
            action="store_true",
            help="Force les dernieres mesures : piece vide + T>26 (demo axe 3)",
        )

    def handle(self, *args, **options):
        room_id = options["room_id"]
        if room_id:
            rooms = Room.objects.filter(id=room_id)
        else:
            rooms = Room.objects.filter(sensors__sensor_type="temperature").distinct()[:1]

        if not rooms.exists():
            self.stderr.write("Aucune piece trouvee.")
            return

        gen = generate_realistic_room(
            n_hours=options["hours"],
            step_minutes=options["step_minutes"],
            seed=42,
            faults=True,
        )
        now = timezone.now()
        # aligne la fin de serie sur maintenant
        last_ts = gen.timestamps[-1]
        offset = now - timezone.make_aware(last_ts) if timezone.is_naive(last_ts) else now - last_ts

        for room in rooms:
            sensors = {
                s.sensor_type: s
                for s in room.sensors.filter(
                    sensor_type__in=("temperature", "humidity", "co2", "motion")
                )
            }
            if "temperature" not in sensors:
                self.stdout.write(f"Skip {room.name}: pas de temperature")
                continue

            if options["reset_room"]:
                SensorData.objects.filter(sensor__room=room).delete()
                self.stdout.write(f"Reset data {room.name}")

            created = 0
            n = len(gen.timestamps)
            for i, ts in enumerate(gen.timestamps):
                ts_aware = timezone.make_aware(ts) if timezone.is_naive(ts) else ts
                ts_aligned = ts_aware + offset
                for stype, vals in gen.values.items():
                    sensor = sensors.get(stype)
                    if not sensor:
                        continue
                    val = float(vals[i])
                    # Demo anticipation : fin de série = vide + chauffage oublié
                    if options["waste_now"] and i >= n - 8:
                        if stype == "motion":
                            val = 0.0
                        elif stype == "temperature":
                            val = 26.5 + 0.15 * (i - (n - 8))
                    unit = UNITS.get(stype, "")
                    fault = (gen.fault_labels.get(stype) or [None] * len(vals))[i]
                    if fault == "gap":
                        continue  # trou volontaire
                    sd = SensorData.objects.create(
                        sensor=sensor,
                        raw_value=str(val),
                        raw_unit=unit,
                        normalized_value=val,
                        normalized_unit=unit,
                        is_imputed=False,
                    )
                    SensorData.objects.filter(pk=sd.pk).update(timestamp=ts_aligned)
                    created += 1

            self.stdout.write(
                self.style.SUCCESS(
                    f"{room.name}: {created} mesures ({options['hours']}h, step={options['step_minutes']}min)"
                    + (" [waste-now]" if options["waste_now"] else "")
                )
            )
