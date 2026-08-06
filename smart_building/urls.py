"""
URL configuration for smart_building project.

The `urlpatterns` list routes URLs to views. For more information please see:
    https://docs.djangoproject.com/en/6.0/topics/http/urls/
Examples:
Function views
    1. Add an import:  from my_app import views
    2. Add a URL to urlpatterns:  path('', views.home, name='home')
Class-based views
    1. Add an import:  from other_app.views import Home
    2. Add a URL to urlpatterns:  path('', Home.as_view(), name='home')
Including another URLconf
    1. Import the include() function: from django.urls import include, path
    2. Add a URL to urlpatterns:  path('blog/', include('blog.urls'))
"""
from django.contrib import admin
from django.urls import path, include
from django.shortcuts import redirect


def home_redirect(request):
    return redirect("accounts:operator_login")


urlpatterns = [
    path("", home_redirect, name="home"),
    path("admin/", admin.site.urls),
    path("dashbord/", include("sensors.urls")),
    path("building/", include("building.urls")),
    path("accounts/", include("accounts.urls")),
    path("api/", include("ai_engine.urls")),
]


# 1. Modifie le texte "Django administration" en haut de chaque page
admin.site.site_header = "Smart Building Admin"

# 2. Modifie le titre du site dans l'onglet du navigateur
admin.site.site_title = "Espace Admin"

# 3. Modifie le titre sur la page de connexion / accueil de l'admin
admin.site.index_title = "Bienvenue dans votre espace de gestion"