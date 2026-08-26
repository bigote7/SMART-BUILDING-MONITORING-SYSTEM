import json
import os
import django
import paho.mqtt.client as mqtt
# =========================
# Configuration Django
# =========================
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smart_building.settings")
django.setup()

# =========================
# Imports Django
# =========================
from sensors.models import Sensor, SensorData
from sensors.normalization import normalize_sensor_value, NormalizationError
from sensors.validators import validate_sensor_value, ValidationErrorSensor
from ai_engine.services import run_agents_for_sensor_data
from ml_engine.services import run_ml_analysis_for_sensor_data
from ml_engine.trust_service import (
    run_trust_analysis_for_sensor_data,
    mark_agents_skipped,
    should_skip_business_agents,
    fill_gaps_before_new_reading,
)
import logging

logger = logging.getLogger(__name__)


# =========================
# Configuration MQTT
# =========================
BROKER = "localhost"
PORT = 1883
TOPIC_FILTER = "building/#"


def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print("Connecté au broker MQTT")
        client.subscribe(TOPIC_FILTER)
        print(f"Abonné à : {TOPIC_FILTER}")
    else:
        print(f"Échec connexion MQTT, code={rc}")


def on_message(client, userdata, msg):
    print(f"\nMessage reçu sur topic : {msg.topic}")

    # =========================
    # 1. Lire et parser le JSON
    # =========================
    try:
        payload_text = msg.payload.decode("utf-8")
        data = json.loads(payload_text)
        print("Payload :", data)
    except Exception as e:
        print(f"Payload JSON invalide : {e}")
        return

    # =========================
    # 2. Extraire les données
    # =========================
    sensor_code = data.get("sensor_code")
    raw_value = data.get("value")
    raw_unit = data.get("unit")

    if sensor_code is None or raw_value is None or raw_unit is None:
        print("Message incomplet : sensor_code, value ou unit manquant")
        return

    # =========================
    # 3. Récupérer le capteur
    # =========================
    try:
        sensor = Sensor.objects.get(sensor_code=sensor_code)
    except Sensor.DoesNotExist:
        print(f"Capteur inconnu : {sensor_code}")
        return

    # =========================
    # 4. Vérifier le topic MQTT
    # =========================
    if sensor.mqtt_topic != msg.topic:
        print("Topic non cohérent avec le capteur enregistré")
        print("Topic reçu    :", msg.topic)
        print("Topic attendu :", sensor.mqtt_topic)
        return

    # =========================
    # 5. Normalisation
    # =========================
    try:
        normalized_value, normalized_unit = normalize_sensor_value(
            sensor_type=sensor.sensor_type,
            value=raw_value,
            unit=raw_unit
        )
    except NormalizationError as e:
        print(f"Erreur de normalisation : {e}")
        return
    except Exception as e:
        print(f"Erreur inattendue pendant la normalisation : {e}")
        return

    # =========================
    # 6. Validation métier
    # =========================
    try:
        validate_sensor_value(sensor.sensor_type, normalized_value)
    except ValidationErrorSensor as e:
        print(f"Erreur de validation métier : {e}")
        return
    except Exception as e:
        print(f"Erreur inattendue pendant la validation : {e}")
        return

    # =========================
    # 7. Stockage SensorData
    # =========================
    sensor_data = SensorData.objects.create(
        sensor=sensor,
        raw_value=str(raw_value),
        raw_unit=raw_unit,
        normalized_value=normalized_value,
        normalized_unit=normalized_unit,
        is_imputed=False,
        imputation_method="",
    )

    print(
        f"Donnée enregistrée : {sensor.sensor_code} | "
        f"brut={raw_value} {raw_unit} | "
        f"normalisé={normalized_value} {normalized_unit}"
    )

    # =========================
    # 7a. Reconstruction des trous (imputation, is_imputed=True)
    # =========================
    try:
        imputed_rows = fill_gaps_before_new_reading(sensor_data)
        if imputed_rows:
            print(
                f"Reconstruction : {len(imputed_rows)} point(s) imputé(s) "
                f"({imputed_rows[0].imputation_method}) — exclus des agents"
            )
    except Exception as e:
        logger.exception(f"Erreur imputation pour SensorData {sensor_data.id}: {e}")
        print(f"Erreur imputation : {e}")

    # =========================
    # 7b. Trust Score (qualité du signal) — historique réel uniquement
    # =========================
    trust = None
    trust_result = None
    try:
        trust, trust_result = run_trust_analysis_for_sensor_data(sensor_data)
        print(
            f"Trust Score : {trust['score']}/100 | "
            f"{trust['status_label']} | raisons={trust['reasons']}"
        )
    except Exception as e:
        logger.exception(f"Erreur Trust Score pour SensorData {sensor_data.id}: {e}")
        print(f"Erreur Trust Score : {e}")

    # Hors service (plus de données) → pas d'agents métier ni ML.
    # Un capteur suspect continue d'alimenter énergie / occupation.
    if should_skip_business_agents(trust):
        mark_agents_skipped(trust_result)
        print(
            f"Agents / ML ignorés (donnée {trust['status_label'].lower()}, "
            f"score={trust['score']})"
        )
        return

    # =========================
    # 8. Appel des agents AI
    # =========================
    try:
        results = run_agents_for_sensor_data(sensor_data)

        if results:
            print("Alertes générées par les agents :")
            for result in results:
                print(
                    f"- [{result['agent']}] "
                    f"{result['severity']} | {result['message']}"
                )
        else:
            print("Aucune alerte générée par les agents.")

    except Exception as e:
        print(f"Erreur pendant l'exécution des agents AI : {e}")
    # Analyse ML
    try:
        run_ml_analysis_for_sensor_data(sensor_data)
    except Exception as e:
        logger.exception(f"Erreur analyse ML pour SensorData {sensor_data.id}: {e}")

def main():
    client = mqtt.Client()
    client.on_connect = on_connect
    client.on_message = on_message

    print(f"Connexion à {BROKER}:{PORT} ...")
    client.connect(BROKER, PORT)
    client.loop_forever()


if __name__ == "__main__":
    main()