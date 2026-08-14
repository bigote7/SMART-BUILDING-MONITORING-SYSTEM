from datetime import datetime, UTC
import paho.mqtt.client as mqtt
import json
import random
import time

BROKER = "localhost"
PORT = 1883

# Démo : Bureau 101 (seed_demo_building). mqtt_client résout via sensor_code.
SENSOR_CODE = "MOTION_001"
TOPIC = "building/1/room/1/motion/MOTION_001"


def main():
    client = mqtt.Client()
    client.connect(BROKER, PORT)

    print(f" Capteur {SENSOR_CODE} connecté")
    print(f" Topic : {TOPIC}")

    while True:
        motion_detected = random.choice([0, 1])

        payload = {
            "sensor_code": SENSOR_CODE,
            "value": motion_detected,
            "unit": "state"
        }

        client.publish(TOPIC, json.dumps(payload))
        print(" Motion envoyé :", payload)

        time.sleep(3)


if __name__ == "__main__":
    main()