from django.db import models

# Create your models here.
from django.db import models
from django.conf import settings

User = settings.AUTH_USER_MODEL


class Building(models.Model):
    name = models.CharField(max_length=100)
    address = models.TextField()

    # Admin propriétaire
    created_by = models.ForeignKey(User, on_delete=models.CASCADE)

    #  Operators assignés
    operators = models.ManyToManyField(
        User,
        related_name="assigned_buildings",
        limit_choices_to={'role': 'operator'},
        blank=True
    )

    # Responsables de bureau (vue client)
    clients = models.ManyToManyField(
        User,
        related_name="client_buildings",
        limit_choices_to={'role': 'client'},
        blank=True
    )

    def __str__(self):
        return self.name


class Floor(models.Model):
    building = models.ForeignKey(Building, on_delete=models.CASCADE, related_name="floors")
    number = models.IntegerField()

    def __str__(self):
        return f"{self.building.name} - Floor {self.number}"


class Room(models.Model):
    floor = models.ForeignKey(Floor, on_delete=models.CASCADE, related_name="rooms")
    name = models.CharField(max_length=100)
    type = models.CharField(max_length=50)

    def __str__(self):
        return self.name