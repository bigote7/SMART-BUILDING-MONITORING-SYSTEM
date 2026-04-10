import json
import os
import django
import paho.mqtt.client as mqtt
# Charger Django
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smart_building.settings")
django.setup()

from sensors.models import Sensor, SensorData
from ai_engine.services import run_agents_for_room

BROKER = "localhost"
PORT = 1883
TOPIC_FILTER = "building/#"


def on_connect(client, userdata, flags, rc):
    if rc == 0:
        print(" Connecté au broker MQTT")
        client.subscribe(TOPIC_FILTER)
        print(f" Abonné à : {TOPIC_FILTER}")
    else:
        print(f" Échec connexion MQTT, code={rc}")


def on_message(client, userdata, msg):
    print(f"\n Message reçu sur topic : {msg.topic}")

    try:
        payload_text = msg.payload.decode("utf-8")
        data = json.loads(payload_text)
        print("Payload :", data)
    except Exception as e:
        print(f" Payload JSON invalide : {e}")
        return

    sensor_code = data.get("sensor_code")
    value = data.get("value")

    if sensor_code is None or value is None:
        print(" Message incomplet : sensor_id ou value manquant")
        return

    try:
        sensor = Sensor.objects.get(sensor_code=sensor_code)
    except Sensor.DoesNotExist:
        print(f" Capteur inconnu : {sensor_code}")
        return

    # Vérification de cohérence topic <-> capteur
    if sensor.mqtt_topic != msg.topic:
        print(" Topic non cohérent avec le capteur enregistré")
        print("   Topic reçu     :", msg.topic)
        print("   Topic attendu  :", sensor.mqtt_topic)
        return

    try:
        numeric_value = float(value)
    except (TypeError, ValueError):
        print(f" Valeur non numérique : {value}")
        return

    SensorData.objects.create(
        sensor=sensor,
        value=numeric_value
    )
    print(run_agents_for_room(sensor.room,sensor))
    run_agents_for_room(sensor.room,sensor)
    print(f" Donnée enregistrée : {sensor.sensor_code} = {numeric_value}")


def main():
    client = mqtt.Client()
    client.on_connect = on_connect
    client.on_message = on_message

    print(f"Connexion à {BROKER}:{PORT} ...")
    client.connect(BROKER, PORT)
    client.loop_forever()


if __name__ == "__main__":
    main()