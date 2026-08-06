from django.contrib import admin
from .models import (
    EnergyWasteModelRegistry,
    MLModelRegistry,
    MLAnomalyResult,
    MLForecastModelRegistry,
    MLForecastResult,
    SensorTrustResult,
    SensorTrustSnapshot,
    RoomOccupancyProfile,
)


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


@admin.register(SensorTrustResult)
class SensorTrustResultAdmin(admin.ModelAdmin):
    list_display = (
        "sensor_data",
        "trust_score",
        "status",
        "method",
        "agents_skipped",
        "created_at",
    )
    list_filter = ("status", "method", "agents_skipped", "created_at")
    search_fields = ("sensor_data__sensor__sensor_code",)


@admin.register(SensorTrustSnapshot)
class SensorTrustSnapshotAdmin(admin.ModelAdmin):
    list_display = (
        "sensor",
        "trust_score",
        "status",
        "method",
        "updated_at",
    )
    list_filter = ("status", "method")
    search_fields = ("sensor__sensor_code",)

@admin.register(RoomOccupancyProfile)
class RoomOccupancyProfileAdmin(admin.ModelAdmin):
    list_display = ("room", "n_observations", "lookback_days", "updated_at")
    search_fields = ("room__name",)


@admin.register(EnergyWasteModelRegistry)
class EnergyWasteModelRegistryAdmin(admin.ModelAdmin):
    """Historique des entraînements d'anticipation énergétique (axe 3)."""

    list_display = (
        "kind",
        "is_active",
        "f1",
        "f1_onset",
        "lead_mean_minutes",
        "temp_mae",
        "source",
        "trained_at",
    )
    list_filter = ("kind", "is_active", "source", "trained_at")
    readonly_fields = ("trained_at", "metrics")
    actions = ("make_champion",)

    @admin.action(description="Servir ce modèle (champion)")
    def make_champion(self, request, queryset):
        if queryset.count() != 1:
            self.message_user(
                request, "Sélectionner exactement un modèle.", level="warning"
            )
            return
        registry = queryset.first()
        registry.activate()
        from .energy_waste_service import reload_bundle

        reload_bundle()
        self.message_user(request, f"Champion : {registry.get_kind_display()}")

