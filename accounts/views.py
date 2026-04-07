from django.contrib.auth import authenticate, login, logout
from django.shortcuts import render, redirect
from django.contrib import messages
from django.contrib.auth.decorators import login_required


def operator_login(request):
    if request.user.is_authenticated:
        if request.user.role == "operator":
            return redirect("accounts:operator_dashboard")
        elif request.user.role == "admin":
            return redirect("/admin/")

    if request.method == "POST":
        username = request.POST.get("username")
        password = request.POST.get("password")

        user = authenticate(request, username=username, password=password)
        
        if user is not None:
            if user.role == "operator":
                login(request, user)
                return redirect("accounts:operator_dashboard")
            else:
                messages.error(request, "Ce compte n'est pas un compte opérateur.")
        else:
            messages.error(request, "Nom d'utilisateur ou mot de passe incorrect.")

    return render(request, "accounts/operator_login.html")


@login_required
def operator_dashboard(request):
    if request.user.role != "operator":
        messages.error(request, "Accès réservé aux opérateurs.")
        return redirect("accounts:operator_login")

    return redirect("building:operator_buildings")


@login_required
def operator_logout(request):
    logout(request)
    return redirect("accounts:operator_login")