from django.db import models
from django.utils import timezone
from sensors.models import Sensor
from django.conf import settings

User = settings.AUTH_USER_MODEL


class Alert(models.Model):

    SEVERITY_CHOICES = [
        ("low", "Low"),
        ("medium", "Medium"),
        ("high", "High"),
    ]

    CATEGORY_CHOICES = [
        ("comfort", "Comfort"),
        ("air_quality", "Air Quality"),
        ("security", "Security"),
        ("lighting", "Lighting"),
        ("water", "Water"),
        ("energy", "Energy"),
        ("other", "Other"),
    ]

    STATUS_CHOICES = [
        ("open", "Open"),
        ("resolved", "Resolved"),
    ]

    sensor = models.ForeignKey(Sensor, on_delete=models.CASCADE)

    message = models.TextField()
    severity = models.CharField(max_length=20, choices=SEVERITY_CHOICES)
    category = models.CharField(
        max_length=20, choices=CATEGORY_CHOICES, default="other"
    )
    agent_name = models.CharField(max_length=50, blank=True, default="")
    status = models.CharField(
        max_length=20, choices=STATUS_CHOICES, default="open"
    )

    handled_by = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True
    )

    created_at = models.DateTimeField(auto_now_add=True)
    resolved_at = models.DateTimeField(null=True, blank=True)

    def resolve(self, user=None):
        self.status = "resolved"
        self.resolved_at = timezone.now()
        if user is not None:
            self.handled_by = user
        self.save(update_fields=["status", "resolved_at", "handled_by"])

    def __str__(self):
        return f"[{self.category}] {self.severity} - {self.message[:50]}"
