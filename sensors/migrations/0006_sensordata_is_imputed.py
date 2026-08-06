# Generated for SensorData.is_imputed (Trust reconstruction phase D)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("sensors", "0005_alter_sensor_sensor_type"),
    ]

    operations = [
        migrations.AddField(
            model_name="sensordata",
            name="is_imputed",
            field=models.BooleanField(
                db_index=True,
                default=False,
                help_text="True = valeur reconstruite (pas un signal capteur réel)",
            ),
        ),
        migrations.AddField(
            model_name="sensordata",
            name="imputation_method",
            field=models.CharField(
                blank=True,
                default="",
                help_text="linear_time | moving_average | knn | extra_trees | …",
                max_length=40,
            ),
        ),
    ]
