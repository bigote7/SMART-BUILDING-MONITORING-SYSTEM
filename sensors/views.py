from django.shortcuts import render
from django.http import JsonResponse
from django.views.decorators.csrf import csrf_exempt
from .models import SensorData
import json
from datetime import datetime
from django.contrib.auth.decorators import login_required


# 1 afficher la page HTML
@login_required
def sensor_page(request):
    return render(request, "sensors/sensor_data.html")

# 3 envoyer les données pour JavaScript
@login_required
def sensor_data_json(request):
    # Récupérer toutes les données des capteurs
    # + charger le capteur lié en même temps
    # + trier du plus récent au plus ancien
    qs = SensorData.objects.select_related('sensor').all().order_by('-timestamp')

    # Transformer les objets Django en liste de dictionnaires Python
    data = [
        {
            "sensor_code": d.sensor.sensor_code,      # code réel du capteur
            "sensor_type": d.sensor.sensor_type,      # type du capteur
            "value": d.value,                         # valeur mesurée
            "timestamp": d.timestamp,                 # date/heure
        }
        for d in qs
    ]

    # Retourner la liste au format JSON
    return JsonResponse(data, safe=False)