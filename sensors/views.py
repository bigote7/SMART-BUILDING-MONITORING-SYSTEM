from django.contrib.auth.decorators import login_required
from django.http import JsonResponse
from django.shortcuts import render, get_object_or_404, redirect
from django.utils import timezone
from building.models import Room
from .models import Sensor, SensorData
from alerts.models import Alert
from ml_engine.models import MLAnomalyResult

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

    sensors = (
        Sensor.objects
        .filter(room=room)
        .order_by("sensor_type", "sensor_code")
    )

    sensor_cards = []

    for sensor in sensors:
        last_data = (
            SensorData.objects
            .filter(sensor=sensor)
            .order_by("-timestamp")
            .first()
        )

        ml_result = None

        if last_data:
            ml_result = (
                MLAnomalyResult.objects
                .filter(sensor_data=last_data)
                .select_related("model")
                .first()
            )

        sensor_cards.append({
            "sensor": sensor,
            "last_data": last_data,
            "ml_result": ml_result,
        })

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
        "sensor_cards": sensor_cards,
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

    now = timezone.now()
    data = []

    ml_sensor_types = ["temperature", "humidity", "co2"]

    for sensor in sensors:
        last_data = (
            SensorData.objects
            .filter(sensor=sensor)
            .order_by("-timestamp")
            .first()
        )

        freshness_status = "offline"
        freshness_message = "Aucune donnée reçue"

        if last_data:
            age_seconds = (now - last_data.timestamp).total_seconds()

            if age_seconds < 10:
                freshness_status = "active"
                freshness_message = "Données récentes"

            elif age_seconds < 20:
                freshness_status = "warning"
                freshness_message = "Données un peu anciennes"

            else:
                freshness_status = "offline"
                freshness_message = "Aucune donnée récente"

        ml_available = False
        ml_is_anomaly = False
        ml_score = None

        if last_data and sensor.sensor_type in ml_sensor_types:
            ml_result = (
                MLAnomalyResult.objects
                .filter(sensor_data=last_data)
                .first()
            )

            if ml_result:
                ml_available = True
                ml_is_anomaly = ml_result.is_anomaly
                ml_score = ml_result.score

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

            "freshness_status": freshness_status,
            "freshness_message": freshness_message,

            # Partie ML
            "ml_available": ml_available,
            "ml_is_anomaly": ml_is_anomaly,
            "ml_score": ml_score,
        })

    return JsonResponse(data, safe=False)