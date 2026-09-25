from django.contrib.auth import authenticate
from django.core.management.base import BaseCommand

from accounts.models import User
from building.models import Building


class Command(BaseCommand):
    help = "Crée le compte client de démo (client / Client123!) et l'assigne aux bâtiments."

    def handle(self, *args, **options):
        user, created = User.objects.get_or_create(
            username="client",
            defaults={"email": "client@example.com", "role": "client"},
        )
        user.role = "client"
        user.is_active = True
        user.set_password("Client123!")
        user.save()

        buildings = Building.objects.all()
        for building in buildings:
            building.clients.add(user)

        ok = authenticate(username="client", password="Client123!")
        if not ok:
            self.stderr.write(self.style.ERROR("Échec authentification après création."))
            return

        names = list(user.client_buildings.values_list("name", flat=True))
        action = "créé" if created else "mis à jour"
        self.stdout.write(
            self.style.SUCCESS(
                f"Compte client {action} : client / Client123!\n"
                f"Bâtiments assignés : {', '.join(names) or 'aucun'}\n"
                f"Connexion : /accounts/client/login/"
            )
        )
