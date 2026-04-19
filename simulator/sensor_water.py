import json
import random
import time
import paho.mqtt.client as mqtt

BROKER = "localhost"
PORT = 1883

SENSOR_CODE = "WATER_001"
TOPIC = "building/1/room/2/water_flow/WATER_001"


def main():
    client = mqtt.Client()
    client.connect(BROKER, PORT)

    print(f"Capteur {SENSOR_CODE} connecté")
    print(f"Publication sur : {TOPIC}")

    while True:
        water_flow_value = round(random.uniform(0.0, 12.0), 2)

        payload = {
            "sensor_code": SENSOR_CODE,
            "value": water_flow_value,
            "unit": "L/min"
        }

        client.publish(TOPIC, json.dumps(payload))
        print("Water flow envoyé :", payload)

        time.sleep(5)


if __name__ == "__main__":
    main()