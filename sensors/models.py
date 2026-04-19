from django.db import models


class Sensor(models.Model):
    SENSOR_TYPES = (
        ("temperature", "Temperature"),
        ("humidity", "Humidity"),
        ("co2", "CO2"),
        ("smoke", "Smoke"),
        ("motion", "Motion"),
        ("light", "Light"),
        ("water_flow", "Water Flow"),
                    )
    sensor_code = models.CharField(max_length=100, unique=True)

    room = models.ForeignKey(
        "building.Room",
        on_delete=models.CASCADE,
        related_name="sensors"
    )

    sensor_type = models.CharField(max_length=50, choices=SENSOR_TYPES)

    mqtt_topic = models.CharField(max_length=255, unique=True, blank=True)

    status = models.CharField(max_length=20, default="active")
    min_threshold = models.FloatField(null=True, blank=True)
    max_threshold = models.FloatField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    def save(self, *args, **kwargs):
        super().save(*args, **kwargs)

        building_id = self.room.floor.building.id
        room_id = self.room.id
        topic = f"building/{building_id}/room/{room_id}/{self.sensor_type}/{self.sensor_code}"

        if self.mqtt_topic != topic:
            self.mqtt_topic = topic
            super().save(update_fields=["mqtt_topic"])

    def __str__(self):
        return f"{self.sensor_code} - {self.sensor_type}"


class SensorData(models.Model):
    sensor = models.ForeignKey(
        Sensor,
        on_delete=models.CASCADE,
        related_name="data"
    )

    # valeur reçue telle qu'elle arrive du capteur
    raw_value = models.CharField(max_length=100)

    # unité reçue (ex: C, F, ppm, %, state...)
    raw_unit = models.CharField(max_length=20, null=True, blank=True)

    # valeur convertie dans l’unité standard du système
    normalized_value = models.FloatField()

    # unité standard du système
    normalized_unit = models.CharField(max_length=20)

    timestamp = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return (
            f"{self.sensor.sensor_code} - "
            f"{self.normalized_value} {self.normalized_unit} @ {self.timestamp}"
        )