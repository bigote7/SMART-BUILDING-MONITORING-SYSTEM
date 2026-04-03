from django.contrib import admin
from .models import Sensor, SensorData


@admin.register(Sensor)
class SensorAdmin(admin.ModelAdmin):
    list_display = ("id", "sensor_code", "sensor_type", "room", "mqtt_topic", "status")
    search_fields = ("sensor_code", "mqtt_topic")
    list_filter = ("sensor_type", "status")
    def get_queryset(self, request):
        qs = super().get_queryset(request)

        if request.user.is_superuser:
            return qs

        if request.user.role == 'admin':
            return qs.filter(room__floor__building__created_by=request.user)

        if request.user.role == 'operator':
            return qs.filter(room__floor__building__operators=request.user)

        return qs.none()


@admin.register(SensorData)
class SensorDataAdmin(admin.ModelAdmin):

    list_display = ("id", "sensor", "value", "timestamp")
    search_fields = ("sensor__sensor_code",)
    list_filter = ("sensor__sensor_type",)

    def get_queryset(self, request):
        qs = super().get_queryset(request)

        if request.user.is_superuser:
            return qs

        if request.user.role == 'admin':
            return qs.filter(sensor__room__floor__building__created_by=request.user)

        if request.user.role == 'operator':
            return qs.filter(sensor__room__floor__building__operators=request.user)

        return qs.none()