from datetime import datetime, UTC
import paho.mqtt.client as mqtt
import json
import random
import time

broker = "localhost"

client = mqtt.Client()
client.connect(broker, 1883)

while True:
    data = {
        "sensor_code": "CO2_001",
        "sensor_type": "co2",
        "value": random.randint(400, 1200),  # ppm
        "timestamp": datetime.now(UTC).isoformat()
    }

    topic = "building/1/room/2/co2/CO2_001"

    client.publish(topic, json.dumps(data))
    print("CO2 sent:", data)

    time.sleep(5)