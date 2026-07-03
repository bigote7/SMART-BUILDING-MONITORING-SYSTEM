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