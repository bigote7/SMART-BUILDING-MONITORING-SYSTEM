from django.contrib.auth import authenticate, login, logout
from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required

from .decorators import client_required, operator_required


def home(request):
    if request.user.is_authenticated:
        if request.user.role == "operator":
            return redirect("accounts:operator_dashboard")
        if request.user.role == "client":
            return redirect("accounts:client_dashboard")
        if request.user.role == "admin" or request.user.is_staff:
            return redirect("/admin/")
    return render(request, "accounts/home.html")


def operator_login(request):
    if request.user.is_authenticated:
        if request.user.role == "operator":
            return redirect("accounts:operator_dashboard")
        if request.user.role == "client":
            return redirect("accounts:client_dashboard")
        if request.user.role == "admin" or request.user.is_staff:
            return redirect("/admin/")

    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")

        user = authenticate(request, username=username, password=password)

        if user is not None:
            if user.role == "operator":
                login(request, user)
                return redirect("accounts:operator_dashboard")
            if user.role == "client":
                messages.error(
                    request,
                    "Ce compte est un espace client. Utilisez la connexion responsable.",
                )
            else:
                messages.error(request, "Ce compte n'est pas un compte opérateur.")
        else:
            messages.error(request, "Nom d'utilisateur ou mot de passe incorrect.")

    return render(request, "accounts/operator_login.html")


def client_login(request):
    if request.user.is_authenticated:
        if request.user.role == "client":
            return redirect("accounts:client_dashboard")
        if request.user.role == "operator":
            return redirect("accounts:operator_dashboard")
        if request.user.role == "admin" or request.user.is_staff:
            return redirect("/admin/")

    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")

        user = authenticate(request, username=username, password=password)

        if user is not None:
            if user.role == "client":
                login(request, user)
                return redirect("accounts:client_dashboard")
            if user.role == "operator":
                messages.error(
                    request,
                    "Ce compte est un espace opérateur. Utilisez la connexion opérateur.",
                )
            else:
                messages.error(request, "Ce compte n'est pas un espace client.")
        else:
            messages.error(request, "Nom d'utilisateur ou mot de passe incorrect.")

    return render(request, "accounts/client_login.html")


@login_required
@operator_required
def operator_dashboard(request):
    return redirect("building:operator_buildings")


@login_required
@client_required
def client_dashboard(request):
    return redirect("building:client_dashboard")


@login_required
def operator_logout(request):
    logout(request)
    return redirect("accounts:operator_login")


@login_required
def client_logout(request):
    logout(request)
    return redirect("accounts:client_login")
