from django.db import models

# Create your models here.
# app/models.py

class SensorData(models.Model):

    sensor_id = models.CharField(max_length=50)
    sensor_type = models.CharField(max_length=50)
    value = models.FloatField()
    timestamp = models.DateTimeField()

    class Meta:
        indexes = [
            models.Index(fields=["sensor_id", "timestamp"])
        ]
