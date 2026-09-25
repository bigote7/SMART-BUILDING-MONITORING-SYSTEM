from django.urls import path
from .views import (
    client_dashboard,
    client_login,
    client_logout,
    operator_dashboard,
    operator_login,
    operator_logout,
)

app_name = "accounts"
urlpatterns = [
    path("login/", operator_login, name="operator_login"),
    path("dashboard/", operator_dashboard, name="operator_dashboard"),
    path("logout/", operator_logout, name="operator_logout"),
    path("client/login/", client_login, name="client_login"),
    path("client/dashboard/", client_dashboard, name="client_dashboard"),
    path("client/logout/", client_logout, name="client_logout"),
]
