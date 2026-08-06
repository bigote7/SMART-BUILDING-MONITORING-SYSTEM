# Generated for RoomOccupancyProfile (axe 2)

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("building", "0001_initial"),
        ("sensors", "0006_sensordata_is_imputed"),
        ("ml_engine", "0004_trust_v2_fields"),
    ]

    operations = [
        migrations.CreateModel(
            name="RoomOccupancyProfile",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("rates", models.JSONField(blank=True, default=list)),
                ("counts", models.JSONField(blank=True, default=list)),
                ("n_observations", models.PositiveIntegerField(default=0)),
                ("lookback_days", models.PositiveSmallIntegerField(default=28)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "motion_sensor",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="sensors.sensor",
                    ),
                ),
                (
                    "room",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="occupancy_profile",
                        to="building.room",
                    ),
                ),
            ],
            options={
                "verbose_name": "Room Occupancy Profile",
                "verbose_name_plural": "Room Occupancy Profiles",
            },
        ),
    ]
