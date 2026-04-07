from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from building.models import Room
from .models import Sensor, SensorData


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

    return render(request, "sensors/operator_room_detail.html", {
        "room": room,
        "floor": room.floor,
        "building": room.floor.building,
        "sensors": sensors
    })


@login_required
@operator_required
def room_sensor_data_json(request, room_id):
    room = get_object_or_404(
        Room.objects.filter(floor__building__operators=request.user).distinct(),
        id=room_id
    )

    qs = (
        SensorData.objects.select_related("sensor")
        .filter(sensor__room=room)
        .order_by("-timestamp")
    )

    data = [
        {
            "sensor_code": d.sensor.sensor_code,
            "sensor_type": d.sensor.sensor_type,
            "status": d.sensor.status,
            "value": d.value,
            "timestamp": d.timestamp,
        }
        for d in qs[:30]
    ]

    return JsonResponse(data, safe=False)