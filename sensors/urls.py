from django.urls import path
from .views import  operator_room_detail, room_sensor_data_json,operator_run_forecast_room,operator_run_forecast_sensor

app_name = "sensors"

urlpatterns = [
    path("operator/rooms/<int:room_id>/", operator_room_detail, name="operator_room_detail"),
    path("operator/rooms/<int:room_id>/data-json/", room_sensor_data_json, name="room_sensor_data_json"),
     path(
        "operator/room/<int:room_id>/forecast/",
        operator_run_forecast_room,
        name="operator_run_forecast_room"
    ),
    path(
    "operator/sensor/<int:sensor_id>/forecast/",
    operator_run_forecast_sensor,
    name="operator_run_forecast_sensor"
),
]