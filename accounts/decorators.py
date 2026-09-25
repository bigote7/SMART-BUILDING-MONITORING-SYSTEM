from django.contrib import messages
from django.shortcuts import redirect


def operator_required(view_func):
  def wrapper(request, *args, **kwargs):
    if not request.user.is_authenticated:
      return redirect("accounts:operator_login")
    if request.user.role != "operator":
      if request.user.role == "client":
        messages.info(request, "Ce compte est un espace client — utilisez la connexion responsable.")
        return redirect("accounts:client_dashboard")
      return redirect("accounts:operator_login")
    return view_func(request, *args, **kwargs)

  return wrapper


def client_required(view_func):
  def wrapper(request, *args, **kwargs):
    if not request.user.is_authenticated:
      return redirect("accounts:client_login")
    if request.user.role != "client":
      if request.user.role == "operator":
        messages.info(request, "Espace réservé aux responsables de bureau.")
        return redirect("accounts:operator_dashboard")
      return redirect("accounts:client_login")
    return view_func(request, *args, **kwargs)

  return wrapper
