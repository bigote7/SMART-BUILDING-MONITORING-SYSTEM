from django.db import models
from sensors.models import Sensor
from django.conf import settings

User = settings.AUTH_USER_MODEL


class Alert(models.Model):

    SEVERITY_CHOICES = [
        ("low", "Low"),
        ("medium", "Medium"),
        ("high", "High"),
    ]

    sensor = models.ForeignKey(Sensor, on_delete=models.CASCADE)

    message = models.TextField()
    severity = models.CharField(max_length=20, choices=SEVERITY_CHOICES)

    handled_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)