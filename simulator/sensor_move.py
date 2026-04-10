from datetime import datetime, UTC
import paho.mqtt.client as mqtt
import json
import random
import time

broker = "localhost"

client = mqtt.Client()
client.connect(broker, 1883)

while True:
    motion_detected = random.choice([0, 1])

    data = {
        "sensor_code": "MOTION_001",
        "sensor_type": "motion",
        "value": motion_detected,
        "timestamp": datetime.now(UTC).isoformat()
    }

    topic = "building/1/room/2/motion/MOTION_001"

    client.publish(topic, json.dumps(data))
    print("Motion sent:", data)

    time.sleep(3)