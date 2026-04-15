import json
import os
import django
import paho.mqtt.client as mqtt

# Charger Django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smart_building.settings")
django.setup()

from sensors.models import Sensor, SensorData
from sensors.normalization import normalize_sensor_value, NormalizationError
from ai_engine.services import run_agents_for_room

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

    # 1) décoder le JSON
    try:
        payload_text = msg.payload.decode("utf-8")
        data = json.loads(payload_text)
        print("Payload :", data)
    except Exception as e:
        print(f"Payload JSON invalide : {e}")
        return

    # 2) récupérer les champs utiles
    sensor_code = data.get("sensor_code")
    raw_value = data.get("value")
    raw_unit = data.get("unit")  # peut être None

    if sensor_code is None or raw_value is None:
        print("Message incomplet : sensor_code ou value manquant")
        return

    # 3) retrouver le capteur dans la base
    try:
        sensor = Sensor.objects.get(sensor_code=sensor_code)
    except Sensor.DoesNotExist:
        print(f"Capteur inconnu : {sensor_code}")
        return

    # 4) vérifier la cohérence topic / capteur
    if sensor.mqtt_topic != msg.topic:
        print("Topic non cohérent avec le capteur enregistré")
        print("Topic reçu    :", msg.topic)
        print("Topic attendu :", sensor.mqtt_topic)
        return

    # 5) normaliser la valeur selon le type du capteur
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

    # 6) sauvegarder la donnée
    sensor_data = SensorData.objects.create(
        sensor=sensor,
        raw_value=str(raw_value),
        raw_unit=raw_unit,
        normalized_value=normalized_value,
        normalized_unit=normalized_unit
    )

    print(
        f"Donnée enregistrée : "
        f"{sensor.sensor_code} | brut={raw_value} {raw_unit} | "
        f"normalisé={normalized_value} {normalized_unit}"
    )

    # 7) lancer les agents AI
    run_agents_for_room(sensor.room, sensor)


def main():
    client = mqtt.Client()
    client.on_connect = on_connect
    client.on_message = on_message

    print(f"Connexion à {BROKER}:{PORT} ...")
    client.connect(BROKER, PORT)
    client.loop_forever()


if __name__ == "__main__":
    main()