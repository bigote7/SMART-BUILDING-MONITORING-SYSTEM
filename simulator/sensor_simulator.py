import requests
import random
import time
from datetime import datetime,UTC

URL = "http://127.0.0.1:8000/dashbord/api/sensor-data/"

while True:

    data = {
        "sensor_id": "temp_01",
        "sensor_type": "temperature",
        "value": random.uniform(20, 25),
        "timestamp": datetime.now(UTC).isoformat()
    }

    requests.post(URL, json=data)

    print("data sent:", data)

    time.sleep(5)

    