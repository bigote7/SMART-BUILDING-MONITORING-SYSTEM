from django.db import models


class MLModelRegistry(models.Model):
    sensor = models.ForeignKey(
        "sensors.Sensor",
        on_delete=models.CASCADE,
        related_name="ml_models"
    )

    model_name = models.CharField(max_length=100, default="OneClassSVM")

    model_path = models.CharField(max_length=255)
    scaler_path = models.CharField(max_length=255)

    trained_at = models.DateTimeField(auto_now_add=True)
    data_points = models.IntegerField(default=0)

    is_active = models.BooleanField(default=True)

    notes = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.model_name} - {self.sensor.sensor_code}"


class MLAnomalyResult(models.Model):
    sensor_data = models.OneToOneField(
        "sensors.SensorData",
        on_delete=models.CASCADE,
        related_name="ml_result"
    )

    model = models.ForeignKey(
        MLModelRegistry,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="predictions"
    )

    is_anomaly = models.BooleanField(default=False)

    score = models.FloatField(null=True, blank=True)

    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "ML Anomaly Result"
        verbose_name_plural = "ML Anomaly Results"

    def __str__(self):
        return f"{self.sensor_data.sensor.sensor_code} - anomaly={self.is_anomaly}"
    

  
from sensors.models import Sensor, SensorData


class MLForecastModelRegistry(models.Model):
    TARGET_TYPES = [
        ("temperature", "Temperature"),
        ("humidity", "Humidity"),
        ("co2", "CO2"),
    ]

    sensor = models.ForeignKey(
        Sensor,
        on_delete=models.CASCADE,
        related_name="forecast_models"
    )

    target_sensor_type = models.CharField(
        max_length=50,
        choices=TARGET_TYPES
    )

    model_name = models.CharField(
        max_length=100,
        default="Linear Regression"
    )

    model_path = models.CharField(max_length=255)
    scaler_path = models.CharField(max_length=255)

    feature_columns = models.JSONField(default=list)

    horizon_seconds = models.IntegerField(default=3600)
    resample_seconds = models.IntegerField(default=5)

    mae = models.FloatField(null=True, blank=True)
    rmse = models.FloatField(null=True, blank=True)
    r2 = models.FloatField(null=True, blank=True)

    data_points = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)

    trained_at = models.DateTimeField(auto_now_add=True)

    notes = models.TextField(blank=True, null=True)

    def __str__(self):
        return f"{self.model_name} Forecast - {self.sensor.sensor_code}"


class MLForecastResult(models.Model):
    sensor = models.ForeignKey(
        Sensor,
        on_delete=models.CASCADE,
        related_name="forecast_results"
    )

    trigger_sensor_data = models.ForeignKey(
        SensorData,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="triggered_forecasts"
    )

    model_registry = models.ForeignKey(
        MLForecastModelRegistry,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="results"
    )

    predicted_value = models.FloatField()
    predicted_unit = models.CharField(max_length=20)

    horizon_seconds = models.IntegerField(default=3600)
    prediction_for = models.DateTimeField()

    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.sensor.sensor_code} forecast = {self.predicted_value}"


class SensorTrustResult(models.Model):
    """Trust Score associé à une mesure SensorData."""

    STATUS_CHOICES = [
        ("reliable", "Fiable"),
        ("suspect", "Suspect"),
        ("offline", "Hors service"),
    ]

    sensor_data = models.OneToOneField(
        SensorData,
        on_delete=models.CASCADE,
        related_name="trust_result",
    )
    trust_score = models.PositiveSmallIntegerField(default=100)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="reliable")
    reasons = models.JSONField(default=list, blank=True)
    method = models.CharField(max_length=50, default="rules_v0")
    agents_skipped = models.BooleanField(default=False)
    v2_status = models.CharField(max_length=20, null=True, blank=True)
    v2_score_raw = models.FloatField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        verbose_name = "Sensor Trust Result"
        verbose_name_plural = "Sensor Trust Results"

    def __str__(self):
        return (
            f"{self.sensor_data.sensor.sensor_code} "
            f"trust={self.trust_score} ({self.status})"
        )


class SensorTrustSnapshot(models.Model):
    """Dernier état de confiance connu pour un capteur."""

    STATUS_CHOICES = SensorTrustResult.STATUS_CHOICES

    sensor = models.OneToOneField(
        Sensor,
        on_delete=models.CASCADE,
        related_name="trust_snapshot",
    )
    trust_score = models.PositiveSmallIntegerField(default=100)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default="reliable")
    reasons = models.JSONField(default=list, blank=True)
    method = models.CharField(max_length=50, default="rules_v0")
    last_sensor_data = models.ForeignKey(
        SensorData,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    # Trust V2 (Isolation Forest) — affichage complément, gate agents = V1
    v2_status = models.CharField(
        max_length=20,
        null=True,
        blank=True,
        help_text="Statut Isolation Forest V2 (complément)",
    )
    v2_score_raw = models.FloatField(
        null=True,
        blank=True,
        help_text="decision_function IsolationForest",
    )
    v2_method = models.CharField(max_length=50, blank=True, default="")
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Sensor Trust Snapshot"
        verbose_name_plural = "Sensor Trust Snapshots"

    def __str__(self):
        return f"{self.sensor.sensor_code} → {self.trust_score} ({self.status})"

class EnergyWasteModelRegistry(models.Model):
    """
    Registre des modèles d'anticipation du gaspillage énergétique (axe 3).

    Un seul modèle est actif à la fois : c'est le « champion » servi par
    `ml_engine.energy_waste_service`. Les entrées inactives conservent
    l'historique des entraînements et permettent de justifier le choix.
    """

    KINDS = [
        ("persistence", "Persistance"),
        ("logistic_regression", "Régression logistique"),
        ("random_forest", "Random Forest"),
        ("rf_multitask", "Random Forest multi-tâches"),
        ("gru_multitask", "GRU multi-tâches (deep learning)"),
    ]
    SOURCES = [
        ("sim", "Simulation"),
        ("db", "Historique réel"),
        ("both", "Simulation + historique"),
    ]

    kind = models.CharField(max_length=40, choices=KINDS)
    method = models.CharField(max_length=60, help_text="Identifiant de version du modèle")
    artifact_path = models.CharField(max_length=255, blank=True, default="")
    meta_path = models.CharField(max_length=255, blank=True, default="")

    source = models.CharField(max_length=10, choices=SOURCES, default="sim")
    window_steps = models.PositiveSmallIntegerField(default=24)
    horizon_steps = models.PositiveSmallIntegerField(default=24)
    step_minutes = models.PositiveSmallIntegerField(default=5)
    temp_threshold = models.FloatField(default=26.0)
    decision_threshold = models.FloatField(default=0.5)

    # Métriques sur le segment de test (jamais vu à l'entraînement).
    f1 = models.FloatField(null=True, blank=True)
    precision = models.FloatField(null=True, blank=True)
    recall = models.FloatField(null=True, blank=True)
    roc_auc = models.FloatField(null=True, blank=True)
    pr_auc = models.FloatField(null=True, blank=True)
    f1_onset = models.FloatField(
        null=True, blank=True, help_text="F1 restreint aux débuts d'épisode"
    )
    temp_mae = models.FloatField(null=True, blank=True)
    occ_mae = models.FloatField(null=True, blank=True)
    lead_mean_minutes = models.FloatField(
        null=True, blank=True, help_text="Délai moyen d'anticipation (min)"
    )
    anticipated_pct = models.FloatField(
        null=True, blank=True, help_text="% d'épisodes anticipés"
    )

    n_train = models.IntegerField(default=0)
    n_val = models.IntegerField(default=0)
    n_test = models.IntegerField(default=0)
    is_active = models.BooleanField(default=False)
    trained_at = models.DateTimeField(auto_now_add=True)
    metrics = models.JSONField(default=dict, blank=True)
    notes = models.TextField(blank=True, default="")

    class Meta:
        verbose_name = "Energy Waste Model"
        verbose_name_plural = "Energy Waste Models"
        ordering = ["-trained_at"]

    def __str__(self):
        flag = " [actif]" if self.is_active else ""
        return f"{self.get_kind_display()} F1={self.f1}{flag}"

    @property
    def horizon_minutes(self) -> int:
        return int(self.horizon_steps * self.step_minutes)

    def activate(self):
        """Rend ce modèle champion et désactive les autres."""
        EnergyWasteModelRegistry.objects.exclude(pk=self.pk).update(is_active=False)
        if not self.is_active:
            self.is_active = True
            self.save(update_fields=["is_active"])
        return self


class RoomOccupancyProfile(models.Model):
    """Densite occupation empirique par piece (jour x heure) - axe 2."""

    room = models.OneToOneField(
        "building.Room",
        on_delete=models.CASCADE,
        related_name="occupancy_profile",
    )
    rates = models.JSONField(default=list, blank=True)
    counts = models.JSONField(default=list, blank=True)
    n_observations = models.PositiveIntegerField(default=0)
    lookback_days = models.PositiveSmallIntegerField(default=28)
    motion_sensor = models.ForeignKey(
        "sensors.Sensor",
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name="+",
    )
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        verbose_name = "Room Occupancy Profile"
        verbose_name_plural = "Room Occupancy Profiles"

    def __str__(self):
        return f"Occupancy {self.room} (n={self.n_observations})"


class KPISnapshot(models.Model):
    """Point horodaté des KPI agrégés (trust, energy, alerts)."""

    recorded_at = models.DateTimeField(db_index=True)

    # Trust KPIs
    trust_health_score = models.PositiveSmallIntegerField(default=100)
    trust_avg_score = models.PositiveSmallIntegerField(null=True, blank=True)
    trust_reliable = models.PositiveSmallIntegerField(default=0)
    trust_suspect = models.PositiveSmallIntegerField(default=0)
    trust_offline = models.PositiveSmallIntegerField(default=0)
    trust_sensors_total = models.PositiveSmallIntegerField(default=0)
    trust_reliable_pct = models.PositiveSmallIntegerField(default=0)
    trust_alerts_avoided = models.PositiveIntegerField(default=0)
    trust_v2_agree_pct = models.PositiveSmallIntegerField(null=True, blank=True)

    # Energy KPIs
    energy_score = models.PositiveSmallIntegerField(default=100)
    energy_rooms_at_risk = models.PositiveSmallIntegerField(default=0)
    energy_predicted_waste = models.PositiveSmallIntegerField(default=0)
    energy_open_alerts = models.PositiveSmallIntegerField(default=0)
    energy_trust_blocked = models.PositiveSmallIntegerField(default=0)

    # Alerts KPIs
    alerts_open_total = models.PositiveSmallIntegerField(default=0)
    alerts_high = models.PositiveSmallIntegerField(default=0)
    alerts_energy = models.PositiveSmallIntegerField(default=0)
    alerts_trust = models.PositiveSmallIntegerField(default=0)

    # MTTR
    mttr_minutes = models.FloatField(null=True, blank=True, help_text="MTTR 24h en minutes")

    class Meta:
        verbose_name = "KPI Snapshot"
        verbose_name_plural = "KPI Snapshots"
        ordering = ["-recorded_at"]
        indexes = [
            models.Index(fields=["recorded_at"]),
        ]

    def __str__(self):
        return f"KPI {self.recorded_at:%Y-%m-%d %H:%M} trust={self.trust_health_score} energy={self.energy_score}"

