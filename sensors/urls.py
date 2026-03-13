from django.urls import path
from . import views

urlpatterns = [

    path('api/sensor-data/', views.sensor_data_post, name='sensor_data_post'),
    path('api/sensor-json/', views.sensor_data_json, name='sensor_data_json'),
    path('sensors/', views.sensor_page, name='sensor_page'),

]