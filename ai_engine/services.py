from alerts.models import Alert
from .agents import (
    ComfortAgent,
    AirQualityAgent,
    SecurityAgent,
    LightingAgent,
    WaterAgent,
    EnergyAgent
)

def run_agents_for_sensor_data(sensor_data):
    sensor = sensor_data.sensor
    value = sensor_data.normalized_value

    agents = [
        ComfortAgent(),
        AirQualityAgent(),
        SecurityAgent(),
        LightingAgent(),
        WaterAgent(),
        EnergyAgent(),  
    ]

    results = []

    for agent in agents:
        result = agent.evaluate(sensor, value)

        if result:
            results.append(result)

            Alert.objects.create(
                sensor=result["sensor"],
                severity=result["severity"],
                message=f'[{result["agent"]}] {result["message"]}'
            )

    return results