# Generated manually for Sensor Trust Score V0

import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ml_engine", "0002_mlforecastmodelregistry_mlforecastresult"),
        ("sensors", "0005_alter_sensor_sensor_type"),
    ]

    operations = [
        migrations.CreateModel(
            name="SensorTrustResult",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("trust_score", models.PositiveSmallIntegerField(default=100)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("reliable", "Fiable"),
                            ("suspect", "Suspect"),
                            ("offline", "Hors service"),
                        ],
                        default="reliable",
                        max_length=20,
                    ),
                ),
                ("reasons", models.JSONField(blank=True, default=list)),
                ("method", models.CharField(default="rules_v0", max_length=50)),
                ("agents_skipped", models.BooleanField(default=False)),
                ("created_at", models.DateTimeField(auto_now_add=True)),
                (
                    "sensor_data",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="trust_result",
                        to="sensors.sensordata",
                    ),
                ),
            ],
            options={
                "verbose_name": "Sensor Trust Result",
                "verbose_name_plural": "Sensor Trust Results",
            },
        ),
        migrations.CreateModel(
            name="SensorTrustSnapshot",
            fields=[
                ("id", models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name="ID")),
                ("trust_score", models.PositiveSmallIntegerField(default=100)),
                (
                    "status",
                    models.CharField(
                        choices=[
                            ("reliable", "Fiable"),
                            ("suspect", "Suspect"),
                            ("offline", "Hors service"),
                        ],
                        default="reliable",
                        max_length=20,
                    ),
                ),
                ("reasons", models.JSONField(blank=True, default=list)),
                ("method", models.CharField(default="rules_v0", max_length=50)),
                ("updated_at", models.DateTimeField(auto_now=True)),
                (
                    "last_sensor_data",
                    models.ForeignKey(
                        blank=True,
                        null=True,
                        on_delete=django.db.models.deletion.SET_NULL,
                        related_name="+",
                        to="sensors.sensordata",
                    ),
                ),
                (
                    "sensor",
                    models.OneToOneField(
                        on_delete=django.db.models.deletion.CASCADE,
                        related_name="trust_snapshot",
                        to="sensors.sensor",
                    ),
                ),
            ],
            options={
                "verbose_name": "Sensor Trust Snapshot",
                "verbose_name_plural": "Sensor Trust Snapshots",
            },
        ),
    ]
