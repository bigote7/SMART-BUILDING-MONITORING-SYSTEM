from django.contrib import admin
from .models import MLModelRegistry, MLAnomalyResult


@admin.register(MLModelRegistry)
class MLModelRegistryAdmin(admin.ModelAdmin):
    list_display = (
        "sensor",
        "model_name",
        "trained_at",
        "data_points",
        "is_active",
    )

    list_filter = ("model_name", "is_active", "trained_at")
    search_fields = ("sensor__sensor_code",)


@admin.register(MLAnomalyResult)
class MLAnomalyResultAdmin(admin.ModelAdmin):
    list_display = (
        "sensor_data",
        "is_anomaly",
        "score",
        "model",
        "created_at",
    )

    list_filter = ("is_anomaly", "created_at")
    search_fields = (
        "sensor_data__sensor__sensor_code",
        "sensor_data__sensor__sensor_type",
    )




from .models import MLForecastModelRegistry, MLForecastResult


@admin.register(MLForecastModelRegistry)
class MLForecastModelRegistryAdmin(admin.ModelAdmin):
    list_display = (
        "sensor",
        "target_sensor_type",
        "model_name",
        "mae",
        "rmse",
        "r2",
        "data_points",
        "is_active",
        "trained_at",
    )

    list_filter = (
        "target_sensor_type",
        "model_name",
        "is_active",
        "trained_at",
    )

    search_fields = (
        "sensor__sensor_code",
        "target_sensor_type",
    )


@admin.register(MLForecastResult)
class MLForecastResultAdmin(admin.ModelAdmin):
    list_display = (
        "sensor",
        "predicted_value",
        "predicted_unit",
        "prediction_for",
        "created_at",
    )

    list_filter = (
        "sensor__sensor_type",
        "created_at",
    )

    search_fields = (
        "sensor__sensor_code",
    )