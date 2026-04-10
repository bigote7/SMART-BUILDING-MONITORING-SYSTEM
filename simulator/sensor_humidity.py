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
        "sensor_code": "HUM_001",
        "sensor_type": "humidity",
        "value": round(random.uniform(40, 70), 2),  # %
        "timestamp": datetime.now(UTC).isoformat()
    }

    topic = "building/1/room/2/humidity/HUM_001"

    client.publish(topic, json.dumps(data))
    print("Humidity sent:", data)

    time.sleep(5)