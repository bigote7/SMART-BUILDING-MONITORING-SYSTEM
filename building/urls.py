from django.urls import path
from .views import (
    operator_buildings,
    operator_energy,
    operator_floors,
    operator_rooms,
    operator_trust,
)

app_name = "building"

urlpatterns = [
    path("operator/buildings/", operator_buildings, name="operator_buildings"),
    path("operator/energy/", operator_energy, name="operator_energy"),
    path("operator/trust/", operator_trust, name="operator_trust"),
    path("operator/buildings/<int:building_id>/floors/", operator_floors, name="operator_floors"),
    path("operator/floors/<int:floor_id>/rooms/", operator_rooms, name="operator_rooms"),
]