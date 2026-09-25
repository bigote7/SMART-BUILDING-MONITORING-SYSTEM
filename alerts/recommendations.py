"""Conseils d'action opérateur — français simple, réutilisable partout."""

KIND_LABELS = {
    "energy_detected": "Énergie (détecté)",
    "energy_forecast": "Énergie (anticipé)",
    "trust": "Fiabilité",
    "occupancy": "Occupation",
    "air": "Qualité de l'air",
    "comfort": "Confort",
    "lighting": "Éclairage",
    "water": "Eau",
    "other": "Autre",
}

KIND_ICONS = {
    "energy_detected": "fa-bolt",
    "energy_forecast": "fa-wand-magic-sparkles",
    "trust": "fa-heart-pulse",
    "occupancy": "fa-user-clock",
    "air": "fa-wind",
    "comfort": "fa-temperature-half",
    "lighting": "fa-lightbulb",
    "water": "fa-droplet",
    "other": "fa-bell",
}


def recommend_action(kind="other", trust_status=None, category=None, agent_name=None):
    """Retourne un conseil court selon le type d'événement."""
    agent = (agent_name or "").lower()
    cat = (category or "").lower()
    kind = (kind or "other").lower()
    trust_status = (trust_status or "").lower()

    if kind == "trust" or cat == "trust":
        if trust_status == "offline":
            return "Vérifier le branchement ou remplacer le capteur."
        if trust_status == "suspect":
            return "Inspecter la pièce avant de faire confiance aux mesures."
        if trust_status == "reliable":
            return "Données utilisables — aucune action urgente."
        return "Contrôler ce capteur et relancer une mesure."

    if kind == "trust_diverge":
        return "V1 et V2 divergent : garder V1 comme référence, puis vérifier le capteur."

    if kind == "energy_forecast" or "forecast" in agent:
        return "Risque dans ~2 h : vérifier la consigne et la présence dans la pièce."

    if kind == "energy_detected" or cat == "energy":
        return "Pièce vide et température élevée : baisser ou couper le chauffage."

    if kind == "occupancy" or cat == "security":
        return "Contrôler la présence dans cette salle."

    if kind == "air" or cat == "air_quality":
        return "Aérer la pièce ou vérifier la ventilation."

    if kind == "comfort" or cat == "comfort":
        return "Ajuster le chauffage ou la climatisation pour revenir dans la zone de confort."

    if kind == "lighting" or cat == "lighting":
        return "Vérifier l’éclairage (allumé sans besoin, ou trop faible)."

    if kind == "water" or cat == "water":
        return "Contrôler une fuite ou une consommation d’eau anormale."

    return "Vérifier la pièce et traiter l’alerte si le problème est confirmé."


def impact_message(kind="other", category=None, severity=None, agent_name=None):
    """Impact occupant / exploitation — phrase courte pour l'opérateur."""
    kind = (kind or "other").lower()
    cat = (category or "").lower()
    sev = (severity or "medium").lower()

    if kind == "trust" or cat == "trust":
        return "Les alertes et l'énergie sur cette zone peuvent être faussées ou absentes."

    if kind in ("energy_detected", "energy_forecast") or cat == "energy":
        if sev == "high":
            return "Confort réduit et surconsommation probable si aucune action."
        return "Risque de gaspillage énergétique ou de confort insuffisant."

    if kind == "occupancy" or cat == "security":
        return "Sécurité ou usage de l'espace potentiellement anormal."

    if kind == "air" or cat == "air_quality":
        return "Confort et concentration des occupants peuvent être dégradés."

    if kind == "comfort" or cat == "comfort":
        return "Conditions thermiques ou hygrométriques inconfortables."

    if kind == "lighting" or cat == "lighting":
        return "Éclairage inadapté (surchauffe ou insuffisant pour l'activité)."

    if kind == "water" or cat == "water":
        return "Risque de dégât ou de consommation d'eau anormale."

    if sev == "high":
        return "Situation prioritaire à traiter rapidement."
    return "Surveiller la pièce et confirmer sur le terrain si besoin."


def ui_kind_from_alert(category="", agent_name=""):
    """Catégorie d'affichage à partir d'une alerte métier."""
    agent = agent_name or ""
    cat = category or "other"
    if agent == "EnergyForecastAgent":
        return "energy_forecast"
    if cat == "energy":
        return "energy_detected"
    if cat == "security":
        return "occupancy"
    if cat == "air_quality":
        return "air"
    if cat in ("comfort", "lighting", "water"):
        return cat
    return "other"
