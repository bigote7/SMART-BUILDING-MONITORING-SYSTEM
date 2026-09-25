from django.contrib import admin

# Register your models here.
from django.contrib import admin
from .models import Building, Floor, Room

@admin.register(Building)
class BuildingAdmin(admin.ModelAdmin):

    list_display = ('name', 'created_by')
    filter_horizontal = ('operators', 'clients')

    def save_model(self, request, obj, form, change):
        if not obj.pk:
            obj.created_by = request.user
        super().save_model(request, obj, form, change)

    def get_queryset(self, request):
        qs = super().get_queryset(request)

        if request.user.is_superuser:
            return qs

        if request.user.role == 'admin':
            return qs.filter(created_by=request.user)

        if request.user.role == 'operator':
            return qs.filter(operators=request.user)

        return qs.none()

    def has_view_permission(self, request, obj=None):
        if obj is None:
            return True

        if request.user.is_superuser:
            return True

        if request.user.role == 'admin':
            return obj.created_by == request.user

        if request.user.role == 'operator':
            return request.user in obj.operators.all()

        return False

    def has_change_permission(self, request, obj=None):
        if obj is None:
            return True
        return obj.created_by == request.user

    def has_delete_permission(self, request, obj=None):
        if obj is None:
            return True
        return obj.created_by == request.user

@admin.register(Floor)
class FloorAdmin(admin.ModelAdmin):

    def get_queryset(self, request):
        qs = super().get_queryset(request)

        if request.user.is_superuser:
            return qs

        if request.user.role == 'admin':
            return qs.filter(building__created_by=request.user)

        if request.user.role == 'operator':
            return qs.filter(building__operators=request.user)

        return qs.none()


@admin.register(Room)
class RoomAdmin(admin.ModelAdmin):

    def get_queryset(self, request):
        qs = super().get_queryset(request)

        if request.user.is_superuser:
            return qs

        if request.user.role == 'admin':
            return qs.filter(floor__building__created_by=request.user)

        if request.user.role == 'operator':
            return qs.filter(floor__building__operators=request.user)

        return qs.none()