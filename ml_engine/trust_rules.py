# ml_engine/trust_rules.py
"""Seuils Trust Score V1 — règles statistiques interprétables (lab + prod)."""

# Score initial et bornes de statut
TRUST_SCORE_MAX = 100
TRUST_RELIABLE_MIN = 70
TRUST_SUSPECT_MIN = 40

# Fenêtre d'historique pour le calcul
TRUST_WINDOW_SIZE = 30
TRUST_MIN_POINTS = 5

# Fraîcheur / désynchronisation
# Démo : seed 10 min + tick live ~2 min — seuils MQTT 3–5 s donnaient
# un faux desync_hard (−35 → 65) sur toute la flotte.
# soft > pas de seed (10 min) pour rester à 100/Fiable sur données normales
# hard = vrai silence (~15 min)
TRUST_GAP_SOFT_SECONDS = 660
TRUST_GAP_HARD_SECONDS = 900
TRUST_GAP_SOFT_PENALTY = 10
TRUST_GAP_HARD_PENALTY = 35

# Capteur bloqué : écart-type quasi nul sur valeurs continues
# 0.05 trop large à 5 s (temp réelle ~0.007 sur 30 pts → faux stuck)
# 0.001 : flat réel quasi constant ; stuck synthétique (std=0) reste détecté
TRUST_STUCK_STD_MAX = 0.001
TRUST_STUCK_PENALTY = 40

# Bruit : pic |Δ| (on regarde les N derniers deltas pour permettre la reprise)
# Seuils par type : un °C et un ppm ne se comparent pas
# (CO2 réel varie de ~12 ppm entre 2 points → 8 ppm donnerait 73 % de faux bruit)
TRUST_NOISE_ABS_DELTA = 8.0  # défaut / types non listés
TRUST_NOISE_ABS_DELTA_BY_TYPE = {
    "temperature": 8.0,
    "humidity": 8.0,
    "co2": 150.0,
    "light": 5000.0,
    "water_flow": 50.0,
}
TRUST_NOISE_LOOKBACK = 5
TRUST_NOISE_PENALTY = 35

# Incohérence voisins (même type, même pièce) — également par type
TRUST_PEER_DELTA_SOFT = 3.0
TRUST_PEER_DELTA_HARD = 8.0
TRUST_PEER_DELTA_BY_TYPE = {
    "temperature": (3.0, 8.0),
    "humidity": (5.0, 15.0),
    "co2": (150.0, 400.0),
    "light": (2000.0, 10000.0),
    "water_flow": (20.0, 100.0),
}
TRUST_PEER_SOFT_PENALTY = 15
TRUST_PEER_HARD_PENALTY = 35

# Plage physique (valeur normalisée) — hors plage = non fiable pour agents énergie
TRUST_RANGE_BY_TYPE = {
    "temperature": (-20.0, 60.0),
    "humidity": (0.0, 100.0),
    "co2": (300.0, 5000.0),
    "light": (0.0, 100000.0),
    "water_flow": (0.0, 1000.0),
}
TRUST_RANGE_PENALTY = 45

# Types concernés par variance / voisins / plage (continus)
TRUST_CONTINUOUS_TYPES = ("temperature", "humidity", "co2", "light", "water_flow")

# Types prioritaires axe 1 (cahier : T, H, CO2)
TRUST_CORE_TYPES = ("temperature", "humidity", "co2")

TRUST_METHOD = "rules_v1"

# Trust V2 (Isolation Forest) — complément ML, gate agents = V1 uniquement
TRUST_V2_ENABLED = True
TRUST_V2_TYPES = ("temperature", "humidity", "co2")  # modèles Isolation Forest par type
TRUST_V2_GATE_AGENTS = False  # False = V1 reste source de vérité pour les agents
TRUST_V2_METHOD = "isolation_forest_v2"
