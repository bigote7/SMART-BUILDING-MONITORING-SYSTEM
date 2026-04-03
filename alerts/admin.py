from django.contrib import admin
from .models import Alert

@admin.register(Alert)
class AlertAdmin(admin.ModelAdmin):

    def get_queryset(self, request):
        qs = super().get_queryset(request)

        if request.user.is_superuser:
            return qs

        if request.user.role == 'admin':
            return qs.filter(sensor__room__floor__building__created_by=request.user)

        if request.user.role == 'operator':
            return qs.filter(sensor__room__floor__building__operators=request.user)

        return qs.none()