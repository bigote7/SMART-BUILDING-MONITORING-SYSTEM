# Generated manually — allow historical SensorData.timestamp on seed/import

from django.db import migrations, models
import django.utils.timezone


class Migration(migrations.Migration):

    dependencies = [
        ("sensors", "0006_sensordata_is_imputed"),
    ]

    operations = [
        migrations.AlterField(
            model_name="sensordata",
            name="timestamp",
            field=models.DateTimeField(
                db_index=True,
                default=django.utils.timezone.now,
            ),
        ),
    ]
