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

    def resolve(self, user=None, note=""):
        now = timezone.now()
        self.status = "resolved"
        self.resolved_at = now
        if user is not None:
            self.handled_by = user
        self.save(update_fields=["status", "resolved_at", "handled_by"])

        response_seconds = int((now - self.created_at).total_seconds())
        AlertIntervention.objects.create(
            alert=self,
            operator=user,
            resolved_at=now,
            response_time_seconds=response_seconds,
            note=note or "",
        )

    def __str__(self):
        return f"[{self.category}] {self.severity} - {self.message[:50]}"


class AlertIntervention(models.Model):
    """Trace chaque résolution d'alerte par un opérateur."""

    alert = models.ForeignKey(
        Alert, on_delete=models.CASCADE, related_name="interventions"
    )
    operator = models.ForeignKey(
        User, on_delete=models.SET_NULL, null=True, blank=True,
        related_name="interventions",
    )
    resolved_at = models.DateTimeField()
    response_time_seconds = models.PositiveIntegerField(
        help_text="Délai entre création de l'alerte et résolution (secondes)",
    )
    note = models.TextField(blank=True, default="")
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Intervention opérateur"
        verbose_name_plural = "Interventions opérateur"
        ordering = ["-resolved_at"]

    def __str__(self):
        op = self.operator.username if self.operator else "—"
        mins = self.response_time_seconds // 60
        return f"{op} → alerte #{self.alert_id} en {mins} min"

    @property
    def response_time_minutes(self):
        return round(self.response_time_seconds / 60, 1)
