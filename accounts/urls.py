from django.urls import path
from .views import operator_login, operator_dashboard, operator_logout

app_name = "accounts"
urlpatterns = [
    path("login/", operator_login, name="operator_login"),
    path("dashboard/", operator_dashboard, name="operator_dashboard"),
    path("logout/", operator_logout, name="operator_logout"),
]