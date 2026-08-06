from alerts.models import Alert
from .agents import (
    ComfortAgent,
    AirQualityAgent,
    SecurityAgent,
    LightingAgent,
    WaterAgent,
    EnergyAgent,
)

AGENT_CATEGORY = {
    "ComfortAgent": "comfort",
    "AirQualityAgent": "air_quality",
    "SecurityAgent": "security",
    "LightingAgent": "lighting",
    "WaterAgent": "water",
    "EnergyAgent": "energy",
    # Alertes préventives produites par le balayage d'anticipation (axe 3).
    "EnergyForecastAgent": "energy",
}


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

            agent_name = result["agent"]
            Alert.objects.create(
                sensor=result["sensor"],
                severity=result["severity"],
                message=result["message"],
                category=AGENT_CATEGORY.get(agent_name, "other"),
                agent_name=agent_name,
                status="open",
            )

    return results
