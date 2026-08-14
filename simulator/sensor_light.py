import json
import random
import time
import paho.mqtt.client as mqtt

BROKER = "localhost"
PORT = 1883

# Démo : Bureau 101 (seed_demo_building). mqtt_client résout via sensor_code.
SENSOR_CODE = "LIGHT_001"
TOPIC = "building/1/room/1/light/LIGHT_001"


def main():
    client = mqtt.Client()
    client.connect(BROKER, PORT)

    print(f"Capteur {SENSOR_CODE} connecté")
    print(f"Publication sur : {TOPIC}")

    while True:
        light_value = round(random.uniform(50, 800), 2)

        payload = {
            "sensor_code": SENSOR_CODE,
            "value": light_value,
            "unit": "lux"
        }

        client.publish(TOPIC, json.dumps(payload))
        print("Light envoyé :", payload)

        time.sleep(5)


if __name__ == "__main__":
    main()