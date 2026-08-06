# Generated for Trust V2 complementary fields on snapshot

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ("ml_engine", "0003_sensor_trust_score"),
    ]

    operations = [
        migrations.AddField(
            model_name="sensortrustsnapshot",
            name="v2_status",
            field=models.CharField(
                blank=True,
                help_text="Statut Isolation Forest V2 (complément, pas le gate agents)",
                max_length=20,
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="sensortrustsnapshot",
            name="v2_score_raw",
            field=models.FloatField(
                blank=True,
                help_text="decision_function IsolationForest (plus élevé = plus normal)",
                null=True,
            ),
        ),
        migrations.AddField(
            model_name="sensortrustsnapshot",
            name="v2_method",
            field=models.CharField(blank=True, default="", max_length=50),
        ),
        migrations.AddField(
            model_name="sensortrustresult",
            name="v2_status",
            field=models.CharField(blank=True, max_length=20, null=True),
        ),
        migrations.AddField(
            model_name="sensortrustresult",
            name="v2_score_raw",
            field=models.FloatField(blank=True, null=True),
        ),
    ]
