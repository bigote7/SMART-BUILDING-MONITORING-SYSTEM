# ai_engine/rules.py

# =========================
# Comfort rules
# =========================
TEMP_MAX = 45
TEMP_MIN = 0

HUMIDITY_MIN = 30
HUMIDITY_MAX = 70


# =========================
# Air quality rules
# =========================
CO2_MAX = 1000


# =========================
# Security rules
# =========================
NIGHT_START_HOUR = 22
NIGHT_END_HOUR = 6


# =========================
# Lighting rules
# =========================
LIGHT_MIN = 150
LIGHT_MAX = 800


# =========================
# Water rules
# =========================
WATER_FLOW_MAX = 20
WATER_LEAK_THRESHOLD = 0.5


# =========================
# Energy rules
# =========================
NO_MOTION_THRESHOLD = 300  # secondes d'absence avant alerte
TEMP_ENERGY_THRESHOLD = 26  # température élevée sans présence
ENERGY_ALERT_COOLDOWN_MINUTES = 30  # anti-spam entre deux alertes énergie