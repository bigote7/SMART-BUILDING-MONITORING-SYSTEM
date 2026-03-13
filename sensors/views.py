from django.shortcuts import render
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from .models import SensorData
import json
from datetime import datetime


# 1 afficher la page HTML
def sensor_page(request):
    return render(request, "sensors/sensor_data.html")

# 3 envoyer les données pour JavaScript
def sensor_data_json(request):
    data = list(
        SensorData.objects.all()
        .order_by('-timestamp')
        .values('sensor_id','sensor_type','value','timestamp')
    )
    return JsonResponse(data, safe=False)