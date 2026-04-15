import json
import random
import time
import paho.mqtt.client as mqtt

BROKER = "localhost"
PORT = 1883

SENSOR_CODE = "TEMP_001"
TOPIC = "building/1/room/2/temperature/TEMP_001"


def main():
    client = mqtt.Client()
    client.connect(BROKER, PORT)

    print(f" Capteur {SENSOR_CODE} connecté à MQTT")
    print(f" Publication sur : {TOPIC}")

    while True:
        # Génération DIRECTE en Fahrenheit
        temperature_value = round(random.uniform(59.0, 86.0), 2)

        payload = {
            "sensor_code": SENSOR_CODE,
            "value": temperature_value,
            "unit": "F"
        }

        client.publish(TOPIC, json.dumps(payload))
        print(" Envoyé :", payload)

        time.sleep(5)


if __name__ == "__main__":
    main()