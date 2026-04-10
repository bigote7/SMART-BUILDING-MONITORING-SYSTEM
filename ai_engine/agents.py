from .rules import TEMP_MAX, TEMP_MIN, HUMIDITY_MIN, HUMIDITY_MAX

class ComfortAgent:

    def evaluate(self, temp, humidity):
        issues = []

        if temp is not None:
            if temp > TEMP_MAX:
                issues.append("Température trop élevée")
            elif temp < TEMP_MIN:
                issues.append("Température trop basse")

        if humidity is not None:
            if humidity > HUMIDITY_MAX:
                issues.append("Humidité trop élevée")
            elif humidity < HUMIDITY_MIN:
                issues.append("Air trop sec")

        if issues:
            return {
                "agent": "comfort",
                "level": "medium",
                "message": " / ".join(issues)
            }

        return None
    
from .rules import CO2_MAX

class AirQualityAgent:

    def evaluate(self, co2):
        if co2 is not None and co2 > CO2_MAX:
            return {
                "agent": "air",
                "level": "high",
                "message": "Qualité d'air dégradée (CO2 élevé)"
            }

        return None
    
class EnergyAgent:

    def evaluate(self, motion, temp):
        if motion == 0 and temp is not None and temp > 26:
            return {
                "agent": "energy",
                "level": "low",
                "message": "Consommation inutile (pièce vide + chaleur)"
            }

        return None
    
class SecurityAgent:

    def evaluate(self, motion, hour):
        if motion == 1 and (hour < 6 or hour > 22):
            return {
                "agent": "security",
                "level": "high",
                "message": "Mouvement suspect détecté (nuit)"
            }

        return None