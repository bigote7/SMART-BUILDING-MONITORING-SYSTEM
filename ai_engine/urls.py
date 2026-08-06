# ai_engine/urls.py
from django.urls import path

from .views import energy_model_api, energy_overview_api

app_name = "ai_engine"

urlpatterns = [
    path("energy/overview/", energy_overview_api, name="energy_overview"),
    path("energy/model/", energy_model_api, name="energy_model"),
]
