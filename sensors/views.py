from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from building.models import Room
from .models import Sensor, SensorData
from alerts.models import Alert


def operator_required(view_func):
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("accounts:operator_login")
        if request.user.role != "operator":
            return redirect("accounts:operator_login")
        return view_func(request, *args, **kwargs)
    return wrapper


@login_required
@operator_required
def operator_room_detail(request, room_id):
    room = get_object_or_404(
        Room.objects.select_related("floor", "floor__building")
        .filter(floor__building__operators=request.user)
        .distinct(),
        id=room_id
    )

    sensors = Sensor.objects.filter(room=room).order_by("sensor_type", "sensor_code")

    alerts = (
        Alert.objects
        .filter(sensor__room=room)
        .select_related("sensor")
        .order_by("-created_at")[:10]
    )

    return render(request, "sensors/operator_room_detail.html", {
        "room": room,
        "floor": room.floor,
        "building": room.floor.building,
        "sensors": sensors,
        "alerts": alerts,
    })


@login_required
@operator_required
def room_sensor_data_json(request, room_id):
    room = get_object_or_404(
        Room.objects.filter(floor__building__operators=request.user).distinct(),
        id=room_id
    )

    sensors = Sensor.objects.filter(room=room).order_by("sensor_type", "sensor_code")

    data = []

    for sensor in sensors:
        last_data = (
            SensorData.objects
            .filter(sensor=sensor)
            .order_by("-timestamp")
            .first()
        )

        data.append({
            "sensor_code": sensor.sensor_code,
            "sensor_type": sensor.sensor_type,
            "mqtt_topic": sensor.mqtt_topic,
            "status": sensor.status,

            "raw_value": last_data.raw_value if last_data else None,
            "raw_unit": last_data.raw_unit if last_data else None,

            "value": last_data.normalized_value if last_data else None,
            "unit": last_data.normalized_unit if last_data else None,

            "timestamp": last_data.timestamp.isoformat() if last_data else None,
        })

    return JsonResponse(data, safe=False)