from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import User


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    model = User

    #  Colonnes affichées
    list_display = ('username', 'email', 'role', 'is_staff', 'is_superuser', 'is_active')
    list_filter = ('role', 'is_staff', 'is_superuser', 'is_active')

    #  Organisation des champs dans la page "modifier user"
    fieldsets = (
        (None, {'fields': ('username', 'password')}),
        ('Informations personnelles', {'fields': ('email',)}),

        ('Rôle', {'fields': ('role',)}),

        ('Permissions', {
            'fields': ('is_active', 'is_staff', 'is_superuser', 'groups', 'user_permissions'),
        }),

        ('Dates', {'fields': ('last_login',)}),
    )

    #  Formulaire de création utilisateur
    add_fieldsets = (
        (None, {
            'classes': ('wide',),
            'fields': ('username', 'email', 'role', 'password1', 'password2'),
        }),
    )

    #  TRÈS IMPORTANT : gestion automatique du staff
    def save_model(self, request, obj, form, change):

        #  si admin → accès admin
        if obj.role == 'admin':
            obj.is_staff = True
        else:
            obj.is_staff = False

        super().save_model(request, obj, form, change)