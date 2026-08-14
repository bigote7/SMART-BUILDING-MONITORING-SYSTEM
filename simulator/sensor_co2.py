import paho.mqtt.client as mqtt
import json
import random
import time

BROKER = "localhost"
PORT = 1883

# Démo : Bureau 101 (seed_demo_building). mqtt_client résout via sensor_code.
SENSOR_CODE = "CO2_001"
TOPIC = "building/1/room/1/co2/CO2_001"


def main():
    client = mqtt.Client()
    client.connect(BROKER, PORT)

    print(f" Capteur {SENSOR_CODE} connecté")
    print(f" Topic : {TOPIC}")

    while True:
        co2_value = random.randint(400, 1200)  # ppm réaliste

        payload = {
            "sensor_code": SENSOR_CODE,
            "value": co2_value,
            "unit": "ppm"
        }

        client.publish(TOPIC, json.dumps(payload))
        print(" CO2 envoyé :", payload)

        time.sleep(5)


if __name__ == "__main__":
    main()