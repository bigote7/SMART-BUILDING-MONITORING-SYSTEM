from django.contrib.auth.decorators import login_required
from django.shortcuts import render, get_object_or_404, redirect
from .models import Building, Floor, Room


def operator_required(view_func):
    def wrapper(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect("accounts:operator_login")
        if request.user.role != "operator":
            return redirect("accounts:operator_login")
        return view_func(request, *args, **kwargs)
    return wrapper


@login_required
@operator_required
def operator_buildings(request):
    buildings = Building.objects.filter(operators=request.user).distinct()
    return render(request, "building/operator_buildings.html", {
        "buildings": buildings
    })


@login_required
@operator_required
def operator_floors(request, building_id):
    building = get_object_or_404(
        Building.objects.filter(operators=request.user).distinct(),
        id=building_id
    )

    floors = Floor.objects.filter(building=building).order_by("number")

    return render(request, "building/operator_floors.html", {
        "building": building,
        "floors": floors
    })


@login_required
@operator_required
def operator_rooms(request, floor_id):
    floor = get_object_or_404(
        Floor.objects.select_related("building")
        .filter(building__operators=request.user)
        .distinct(),
        id=floor_id
    )

    rooms = Room.objects.filter(floor=floor).order_by("name")

    return render(request, "building/operator_rooms.html", {
        "building": floor.building,
        "floor": floor,
        "rooms": rooms
    })