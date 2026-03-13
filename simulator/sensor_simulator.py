from datetime import datetime,UTC,timezone
import paho.mqtt.client as mqtt
import json
import random
import time

broker = "localhost"

client = mqtt.Client()

client.connect(broker,1883)

while True:

    data = {
        "sensor_id": "temp_01",
        "sensor_type": "temperature",
        "value": random.uniform(20, 25),
        "timestamp": datetime.now(timezone.utc).isoformat()
    }

    client.publish("building/sensors", json.dumps(data))

    print("data sent")

    time.sleep(5)

    