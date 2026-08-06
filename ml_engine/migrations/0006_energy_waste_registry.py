from django.db import migrations, models


class Migration(migrations.Migration):
    """Registre des modèles d'anticipation du gaspillage énergétique (axe 3)."""

    dependencies = [
        ("ml_engine", "0005_room_occupancy_profile"),
    ]

    operations = [
        migrations.CreateModel(
            name="EnergyWasteModelRegistry",
            fields=[
                (
                    "id",
                    models.AutoField(
                        auto_created=True,
                        primary_key=True,
                        serialize=False,
                        verbose_name="ID",
                    ),
                ),
                (
                    "kind",
                    models.CharField(
                        choices=[
                            ("persistence", "Persistance"),
                            ("logistic_regression", "Régression logistique"),
                            ("random_forest", "Random Forest"),
                            ("rf_multitask", "Random Forest multi-tâches"),
                            ("gru_multitask", "GRU multi-tâches (deep learning)"),
                        ],
                        max_length=40,
                    ),
                ),
                (
                    "method",
                    models.CharField(
                        help_text="Identifiant de version du modèle", max_length=60
                    ),
                ),
                ("artifact_path", models.CharField(blank=True, default="", max_length=255)),
                ("meta_path", models.CharField(blank=True, default="", max_length=255)),
                (
                    "source",
                    models.CharField(
                        choices=[
                            ("sim", "Simulation"),
                            ("db", "Historique réel"),
                            ("both", "Simulation + historique"),
                        ],
                        default="sim",
                        max_length=10,
                    ),
                ),
                ("window_steps", models.PositiveSmallIntegerField(default=24)),
                ("horizon_steps", models.PositiveSmallIntegerField(default=24)),
                ("step_minutes", models.PositiveSmallIntegerField(default=5)),
                ("temp_threshold", models.FloatField(default=26.0)),
                ("decision_threshold", models.FloatField(default=0.5)),
                ("f1", models.FloatField(blank=True, null=True)),
                ("precision", models.FloatField(blank=True, null=True)),
                ("recall", models.FloatField(blank=True, null=True)),
                ("roc_auc", models.FloatField(blank=True, null=True)),
                ("pr_auc", models.FloatField(blank=True, null=True)),
                (
                    "f1_onset",
                    models.FloatField(
                        blank=True,
                        help_text="F1 restreint aux débuts d'épisode",
                        null=True,
                    ),
                ),
                ("temp_mae", models.FloatField(blank=True, null=True)),
                ("occ_mae", models.FloatField(blank=True, null=True)),
                (
                    "lead_mean_minutes",
                    models.FloatField(
                        blank=True,
                        help_text="Délai moyen d'anticipation (min)",
                        null=True,
                    ),
                ),
                (
                    "anticipated_pct",
                    models.FloatField(
                        blank=True, help_text="% d'épisodes anticipés", null=True
                    ),
                ),
                ("n_train", models.IntegerField(default=0)),
                ("n_val", models.IntegerField(default=0)),
                ("n_test", models.IntegerField(default=0)),
                ("is_active", models.BooleanField(default=False)),
                ("trained_at", models.DateTimeField(auto_now_add=True)),
                ("metrics", models.JSONField(blank=True, default=dict)),
                ("notes", models.TextField(blank=True, default="")),
            ],
            options={
                "verbose_name": "Energy Waste Model",
                "verbose_name_plural": "Energy Waste Models",
                "ordering": ["-trained_at"],
            },
        ),
    ]
