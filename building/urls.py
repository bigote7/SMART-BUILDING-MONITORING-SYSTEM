from django.urls import path
from .views import (
    api_interventions,
    api_kpi_history,
    operator_alerts,
    operator_buildings,
    operator_energy,
    operator_floors,
    operator_refresh_live,
    operator_resolve_alert,
    operator_rooms,
    operator_trust,
)

app_name = "building"

urlpatterns = [
    path("operator/buildings/", operator_buildings, name="operator_buildings"),
    path("operator/energy/", operator_energy, name="operator_energy"),
    path("operator/trust/", operator_trust, name="operator_trust"),
    path("operator/alerts/", operator_alerts, name="operator_alerts"),
    path(
        "operator/alerts/<int:alert_id>/resolve/",
        operator_resolve_alert,
        name="operator_resolve_alert",
    ),
    path("operator/api/kpi-history/", api_kpi_history, name="api_kpi_history"),
    path("operator/api/interventions/", api_interventions, name="api_interventions"),
    path(
        "operator/refresh-live/",
        operator_refresh_live,
        name="operator_refresh_live",
    ),
    path("operator/buildings/<int:building_id>/floors/", operator_floors, name="operator_floors"),
    path("operator/floors/<int:floor_id>/rooms/", operator_rooms, name="operator_rooms"),
]