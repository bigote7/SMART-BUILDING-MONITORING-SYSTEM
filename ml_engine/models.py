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