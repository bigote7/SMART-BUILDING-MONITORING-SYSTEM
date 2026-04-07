from django.urls import path
from .views import  operator_room_detail, room_sensor_data_json

app_name = "sensors"

urlpatterns = [
    path("operator/rooms/<int:room_id>/", operator_room_detail, name="operator_room_detail"),
    path("operator/rooms/<int:room_id>/data-json/", room_sensor_data_json, name="room_sensor_data_json"),
]