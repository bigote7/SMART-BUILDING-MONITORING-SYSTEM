import paho.mqtt.client as mqtt
import json
import random
import time

BROKER = "localhost"
PORT = 1883

# Démo : Bureau 101 (seed_demo_building). mqtt_client résout via sensor_code.
SENSOR_CODE = "HUM_001"
TOPIC = "building/1/room/1/humidity/HUM_001"


def main():
    client = mqtt.Client()
    client.connect(BROKER, PORT)

    print(f" Capteur {SENSOR_CODE} connecté")
    print(f" Topic : {TOPIC}")

    while True:
        humidity_value = round(random.uniform(40, 70), 2)

        payload = {
            "sensor_code": SENSOR_CODE,
            "value": humidity_value,
            "unit": "%"
        }

        client.publish(TOPIC, json.dumps(payload))
        print(" Humidité envoyée :", payload)

        time.sleep(5)


if __name__ == "__main__":
    main()