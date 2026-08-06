"""
Construit / affiche les profils d'occupation par piece (axe 2).

Usage:
  python manage.py refresh_occupancy_profiles
  python manage.py refresh_occupancy_profiles --seed-history
"""
from __future__ import annotations

from datetime import timedelta

from django.core.management.base import BaseCommand
from django.utils import timezone

from building.models import Room
from ml_engine.occupancy_service import (
    refresh_all_profiles,
    room_occupancy_summary,
)
from sensors.models import SensorData


def _seed_motion_history_clean(room, days=21):
    motion = room.sensors.filter(sensor_type="motion").first()
    if not motion:
        return 0
    SensorData.objects.filter(sensor=motion).delete()
    now = timezone.now()
    created = 0
    steps = days * 48  # point toutes les 30 min
    for i in range(steps):
        ts = now - timedelta(minutes=30 * (steps - 1 - i))
        wd = ts.weekday()
        h = ts.hour
        if wd < 5 and 9 <= h < 18:
            present = (i % 5) != 0
        elif wd < 5 and (7 <= h < 9 or 18 <= h < 20):
            present = (i % 4) == 0
        elif wd >= 5:
            present = (i % 40) == 0
        else:
            present = (i % 25) == 0
        sd = SensorData.objects.create(
            sensor=motion,
            raw_value=str(int(present)),
            raw_unit="state",
            normalized_value=float(int(present)),
            normalized_unit="state",
            is_imputed=False,
        )
        SensorData.objects.filter(pk=sd.pk).update(timestamp=ts)
        created += 1
    return created


class Command(BaseCommand):
    help = "Recalcule les profils d'occupation jour x heure par piece"

    def add_arguments(self, parser):
        parser.add_argument(
            "--seed-history",
            action="store_true",
            help="Genere un historique motion synthetique (bureau 9-18) puis calcule les profils",
        )
        parser.add_argument("--days", type=int, default=21)

    def handle(self, *args, **options):
        if options["seed_history"]:
            total = 0
            rooms = Room.objects.filter(sensors__sensor_type="motion").distinct()
            for room in rooms:
                n = _seed_motion_history_clean(room, days=options["days"])
                total += n
                self.stdout.write(f"  seed motion {room.name}: {n} points")
            self.stdout.write(self.style.SUCCESS(f"Seed total: {total} mesures"))

        done = refresh_all_profiles(lookback_days=max(options["days"], 28))
        self.stdout.write(self.style.SUCCESS(f"Profils mis a jour: {done} piece(s)"))

        for room in Room.objects.filter(occupancy_profile__isnull=False)[:10]:
            s = room_occupancy_summary(room)
            top = s.get("top_slots") or []
            head = ", ".join(
                f"{t['day']}{t['hour']}h={t['rate']}" for t in top[:3]
            )
            self.stdout.write(
                f"  {room.name}: n={s.get('n_observations')} top=[{head}]"
            )
