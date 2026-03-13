from django.shortcuts import render
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from .models import SensorData
import json
from datetime import datetime


# 1 afficher la page HTML
def sensor_page(request):
    return render(request, "sensors/sensor_data.html")


# 2 recevoir les données du script Python (POST)
@csrf_exempt
def sensor_data_post(request):
    if request.method == "POST":
        data = json.loads(request.body)

        SensorData.objects.create(
            sensor_id=data.get("sensor_id"),
            sensor_type=data.get("sensor_type"),
            value=data.get("value"),
            timestamp=datetime.fromisoformat(data.get("timestamp"))
        )

        return JsonResponse({"status": "ok"})


# 3 envoyer les données pour JavaScript
def sensor_data_json(request):
    data = list(
        SensorData.objects.all()
        .order_by('-timestamp')
        .values('sensor_id','sensor_type','value','timestamp')
    )
    return JsonResponse(data, safe=False)