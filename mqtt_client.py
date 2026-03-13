import json
import django 
import os
import paho.mqtt.client as mqtt

os.environ.setdefault('DJANGO_SETTINGS_MODULE', 'smart_building.settings')
django.setup()

from sensors.models import SensorData

BROKER = "localhost"
PORT = 1883
TOPIC = "building/sensors"


def on_connect(client, userdata, flags, rc):
    print("Connected to MQTT broker")

    client.subscribe(TOPIC)


def on_message(client, userdata, msg):

    print("Message received:", msg.payload)

    data = json.loads(msg.payload.decode())

    SensorData.objects.create(
        sensor_id=data["sensor_id"],
        sensor_type=data["sensor_type"],
        value=data["value"],
        timestamp=data["timestamp"]
    )


client = mqtt.Client()

client.on_connect = on_connect
client.on_message = on_message

client.connect(BROKER, PORT)

client.loop_forever()