"""
Peuple un bâtiment de démo (2 étages, 4 salles, capteurs, historique, alertes).

Idempotent : relancer ne duplique pas salles / codes capteurs.
--reset-data (off par défaut) efface uniquement les mesures des salles démo.

Usage :
  py -3.11 manage.py seed_demo_building
  py -3.11 manage.py seed_demo_building --days 7
  py -3.11 manage.py seed_demo_building --reset-data
"""
from __future__ import annotations

from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

from alerts.models import Alert
from building.models import Building, Floor, Room
from ml_engine.realistic_data import generate_realistic_room
from ml_engine.trust_service import (
    mark_agents_skipped,
    run_trust_analysis_for_sensor_data,
)
from sensors.models import Sensor, SensorData

UNITS = {
    "temperature": "C",
    "humidity": "%",
    "co2": "ppm",
    "motion": "state",
    "light": "lux",
}

DEMO_ROOMS = [
    {
        "floor": 1,
        "name": "Bureau 101",
        "type": "office",
        "suffix": "101",
        "legacy_codes": True,
        "seed": 42,
        "scenario": "normal",
    },
    {
        "floor": 1,
        "name": "Réunion 102",
        "type": "meeting",
        "suffix": "102",
        "legacy_codes": False,
        "seed": 101,
        "scenario": "waste",
    },
    {
        "floor": 2,
        "name": "Openspace 201",
        "type": "openspace",
        "suffix": "201",
        "legacy_codes": False,
        "seed": 201,
        "scenario": "trust_stuck",
    },
    {
        "floor": 2,
        "name": "Classe 202",
        "type": "classroom",
        "suffix": "202",
        "legacy_codes": False,
        "seed": 303,
        "scenario": "occupancy",
    },
]

SENSOR_TYPES = ("temperature", "motion", "humidity", "co2", "light")
CODE_PREFIX = {
    "temperature": "TEMP",
    "motion": "MOTION",
    "humidity": "HUM",
    "co2": "CO2",
    "light": "LIGHT",
}


class Command(BaseCommand):
    help = (
        "Seed démo : 2 étages, 4 salles, capteurs, historique réaliste, "
        "situations Trust / énergie / occupation"
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--days",
            type=int,
            default=3,
            help="Jours d'historique (2–7 recommandé, défaut 3)",
        )
        parser.add_argument(
            "--step-minutes",
            type=int,
            default=10,
            help="Pas des séries en minutes (défaut 10)",
        )
        parser.add_argument(
            "--reset-data",
            action="store_true",
            help=(
                "Efface les SensorData des capteurs des salles démo avant "
                "réinjection. N'efface PAS le bâtiment / les salles."
            ),
        )
        parser.add_argument(
            "--reset",
            action="store_true",
            help="Alias de --reset-data (off par défaut, n'écrase pas toute la base)",
        )

    def handle(self, *args, **options):
        days = max(2, min(int(options["days"]), 14))
        step = max(5, int(options["step_minutes"]))
        reset_data = bool(options["reset_data"] or options["reset"])

        with transaction.atomic():
            building = self._ensure_building()
            operator = self._assign_operator(building)
            floors = self._ensure_floors(building)
            rooms = self._ensure_rooms(floors)
            sensors_by_room = self._ensure_sensors(rooms)

        if reset_data:
            sensor_ids = [
                s.id
                for sensors in sensors_by_room.values()
                for s in sensors.values()
            ]
            deleted, _ = SensorData.objects.filter(sensor_id__in=sensor_ids).delete()
            self.stdout.write(f"Reset data : {deleted} mesures des salles démo supprimées.")

        hours = days * 24
        total_points = 0
        for spec, room in zip(DEMO_ROOMS, rooms):
            n = self._seed_history(
                room,
                sensors_by_room[room.id],
                spec=spec,
                hours=hours,
                step_minutes=step,
            )
            total_points += n

        alerts_created = self._seed_demo_alerts(rooms, sensors_by_room)
        trust_info = self._seed_trust_suspect(rooms, sensors_by_room)

        self.stdout.write("")
        self.stdout.write(self.style.SUCCESS("=== Démo bâtiment prête ==="))
        self.stdout.write(f"Bâtiment : {building.name} (id={building.id})")
        if operator:
            self.stdout.write(f"Opérateur : {operator.username}")
        else:
            self.stdout.write(
                self.style.WARNING(
                    "Utilisateur 'operateur' introuvable - cree-le puis relance."
                )
            )
        for spec, room in zip(DEMO_ROOMS, rooms):
            sensors = sensors_by_room[room.id]
            self.stdout.write(
                f"  Étage {room.floor.number} · {room.name} (id={room.id}) "
                f"[{spec['scenario']}]"
            )
            for stype in SENSOR_TYPES:
                s = sensors.get(stype)
                if s:
                    self.stdout.write(f"      {s.sensor_code:12s}  {s.mqtt_topic}")
        self.stdout.write(
            self.style.SUCCESS(
                f"{total_points} mesures injectées ({days} j, pas={step} min)"
            )
        )
        self.stdout.write(f"Alertes métier ouvertes créées/conservées : {alerts_created}")
        if trust_info:
            self.stdout.write(f"Trust suspect : {trust_info}")
        self.stdout.write("UI : http://127.0.0.1:8000/building/operator/alerts/")
        self.stdout.write("Compte : operateur / Operateur123!")

    def _ensure_building(self) -> Building:
        User = get_user_model()
        operator = User.objects.filter(username="operateur").first()
        building = None
        if operator:
            building = operator.assigned_buildings.order_by("id").first()
        if building is None:
            building = Building.objects.order_by("id").first()
        if building is None:
            owner = (
                User.objects.filter(role="admin").first()
                or User.objects.filter(is_superuser=True).first()
                or operator
            )
            if owner is None:
                raise SystemExit(
                    "Aucun utilisateur pour créer le bâtiment. "
                    "Crée d'abord un admin ou l'opérateur."
                )
            building = Building.objects.create(
                name="Smart Building Demo",
                address="Campus démo",
                created_by=owner,
            )
            self.stdout.write(f"Bâtiment créé : {building.name}")
        else:
            self.stdout.write(f"Bâtiment réutilisé : {building.name} (id={building.id})")
        return building

    def _assign_operator(self, building: Building):
        User = get_user_model()
        operator = User.objects.filter(username="operateur").first()
        if operator:
            if operator.role != "operator":
                operator.role = "operator"
                operator.save(update_fields=["role"])
            building.operators.add(operator)
        return operator

    def _ensure_floors(self, building: Building) -> dict[int, Floor]:
        floors = {}
        for number in (1, 2):
            floor, created = Floor.objects.get_or_create(
                building=building,
                number=number,
            )
            floors[number] = floor
            if created:
                self.stdout.write(f"Étage {number} créé")
        return floors

    def _ensure_rooms(self, floors: dict[int, Floor]) -> list[Room]:
        rooms = []
        legacy_room = None
        temp001 = Sensor.objects.filter(sensor_code="TEMP_001").select_related("room").first()
        if temp001:
            legacy_room = temp001.room

        for spec in DEMO_ROOMS:
            floor = floors[spec["floor"]]
            room = Room.objects.filter(floor__building=floor.building, name=spec["name"]).first()
            if room is None and spec["legacy_codes"] and legacy_room is not None:
                room = legacy_room
                changed = []
                if room.name != spec["name"]:
                    room.name = spec["name"]
                    changed.append("name")
                if room.type != spec["type"]:
                    room.type = spec["type"]
                    changed.append("type")
                if room.floor_id != floor.id:
                    room.floor = floor
                    changed.append("floor")
                if changed:
                    room.save(update_fields=changed)
                    self.stdout.write(f"Salle existante renommee -> {room.name}")
            if room is None:
                room = Room.objects.create(
                    floor=floor,
                    name=spec["name"],
                    type=spec["type"],
                )
                self.stdout.write(f"Salle créée : {room.name}")
            elif room.floor_id != floor.id:
                room.floor = floor
                room.save(update_fields=["floor"])
            rooms.append(room)
        return rooms

    def _sensor_code(self, spec: dict, sensor_type: str) -> str:
        if spec.get("legacy_codes"):
            return f"{CODE_PREFIX[sensor_type]}_001"
        return f"{CODE_PREFIX[sensor_type]}_{spec['suffix']}"

    def _ensure_sensors(self, rooms: list[Room]) -> dict[int, dict[str, Sensor]]:
        by_room = {}
        for spec, room in zip(DEMO_ROOMS, rooms):
            sensors = {}
            for stype in SENSOR_TYPES:
                code = self._sensor_code(spec, stype)
                sensor = Sensor.objects.filter(sensor_code=code).first()
                if sensor is None:
                    sensor = Sensor.objects.create(
                        sensor_code=code,
                        room=room,
                        sensor_type=stype,
                        status="active",
                    )
                else:
                    changed = []
                    if sensor.room_id != room.id:
                        sensor.room = room
                        changed.append("room")
                    if sensor.sensor_type != stype:
                        sensor.sensor_type = stype
                        changed.append("sensor_type")
                    if changed:
                        sensor.save(update_fields=changed)
                    else:
                        sensor.save()  # recale mqtt_topic
                sensors[stype] = sensor
            by_room[room.id] = sensors
        return by_room

    def _seed_history(self, room, sensors, spec, hours, step_minutes) -> int:
        existing = SensorData.objects.filter(
            sensor__in=[s for s in sensors.values() if s.sensor_type != "light"]
        ).exists()
        if existing:
            self.stdout.write(
                f"{room.name} : historique deja present - skip "
                "(utilise --reset-data pour regenerer)"
            )
            return 0

        gen = generate_realistic_room(
            n_hours=hours,
            step_minutes=step_minutes,
            seed=spec["seed"],
            faults=spec["scenario"] != "normal",
        )
        now = timezone.now()
        last_ts = gen.timestamps[-1]
        last_aware = timezone.make_aware(last_ts) if timezone.is_naive(last_ts) else last_ts
        offset = now - last_aware
        n = len(gen.timestamps)
        batch = []

        for i, ts in enumerate(gen.timestamps):
            ts_aware = timezone.make_aware(ts) if timezone.is_naive(ts) else ts
            ts_aligned = ts_aware + offset
            for stype, vals in gen.values.items():
                sensor = sensors.get(stype)
                if not sensor:
                    continue
                val = float(vals[i])
                if spec["scenario"] == "waste" and i >= n - 12:
                    if stype == "motion":
                        val = 0.0
                    elif stype == "temperature":
                        val = 26.4 + 0.12 * (i - (n - 12))
                if spec["scenario"] == "trust_stuck" and stype == "humidity" and i >= n - 40:
                    val = 48.0
                if spec["scenario"] == "occupancy" and i >= n - 6:
                    if stype == "motion":
                        val = 1.0
                unit = UNITS.get(stype, "")
                fault = (gen.fault_labels.get(stype) or [None] * len(vals))[i]
                if fault == "gap":
                    continue
                batch.append(
                    SensorData(
                        sensor=sensor,
                        raw_value=str(round(val, 3)),
                        raw_unit=unit,
                        normalized_value=val,
                        normalized_unit=unit,
                        is_imputed=False,
                        timestamp=ts_aligned,
                    )
                )

            light = sensors.get("light")
            if light:
                h = ts.hour + ts.minute / 60.0
                occ = float(gen.values["motion"][i]) if "motion" in gen.values else 0.0
                lux = 80.0 + occ * 420.0 + (40.0 if 8 <= h < 19 else -40.0)
                batch.append(
                    SensorData(
                        sensor=light,
                        raw_value=str(round(lux, 2)),
                        raw_unit="lux",
                        normalized_value=float(lux),
                        normalized_unit="lux",
                        is_imputed=False,
                        timestamp=ts_aligned,
                    )
                )

        created = SensorData.objects.bulk_create(batch, batch_size=500)
        for sd, src in zip(created, batch):
            sd.timestamp = src.timestamp
        SensorData.objects.bulk_update(created, ["timestamp"], batch_size=500)
        self.stdout.write(f"{room.name} : {len(created)} mesures ({hours} h)")
        return len(created)

    def _seed_demo_alerts(self, rooms, sensors_by_room) -> int:
        created = 0
        for spec, room in zip(DEMO_ROOMS, rooms):
            sensors = sensors_by_room[room.id]
            if spec["scenario"] == "waste":
                sensor = sensors.get("temperature")
                if sensor and not Alert.objects.filter(
                    sensor=sensor, status="open", category="energy"
                ).exists():
                    Alert.objects.create(
                        sensor=sensor,
                        message=(
                            f"Gaspillage énergétique (démo) : {room.name} vide "
                            "et température > 26 °C."
                        ),
                        severity="high",
                        category="energy",
                        agent_name="EnergyWasteAgent",
                        status="open",
                    )
                    created += 1
            if spec["scenario"] == "occupancy":
                sensor = sensors.get("motion")
                if sensor and not Alert.objects.filter(
                    sensor=sensor, status="open", category="security"
                ).exists():
                    Alert.objects.create(
                        sensor=sensor,
                        message=(
                            f"Occupation anormale (démo) dans {room.name} "
                            "hors plage habituelle."
                        ),
                        severity="medium",
                        category="security",
                        agent_name="OccupancyAgent",
                        status="open",
                    )
                    created += 1
        return created

    def _seed_trust_suspect(self, rooms, sensors_by_room) -> str:
        for spec, room in zip(DEMO_ROOMS, rooms):
            if spec["scenario"] != "trust_stuck":
                continue
            hum = sensors_by_room[room.id].get("humidity")
            if not hum:
                continue
            last = hum.data.order_by("-timestamp").first()
            if last is None:
                return ""
            trust, result = run_trust_analysis_for_sensor_data(last)
            if not trust.get("is_reliable"):
                mark_agents_skipped(result)
            return (
                f"{hum.sensor_code} -> V1 {trust.get('score')} "
                f"{trust.get('status')} ({room.name})"
            )
        return ""
