class NormalizationError(Exception):
    pass


STANDARD_UNITS = {
    "temperature": "C",
    "humidity": "%",
    "co2": "ppm",
    "smoke": "ppm",
    "motion": "state",
}


def normalize_sensor_value(sensor_type, value, unit=None):
    """
    Retourne un tuple :
    (normalized_value, normalized_unit)
    """

    if sensor_type == "temperature":
        return normalize_temperature(value, unit)

    elif sensor_type == "humidity":
        return normalize_humidity(value, unit)

    elif sensor_type == "co2":
        return normalize_co2(value, unit)

    elif sensor_type == "smoke":
        return normalize_smoke(value, unit)

    elif sensor_type == "motion":
        return normalize_motion(value, unit)

    raise NormalizationError(f"Type de capteur non supporté : {sensor_type}")


def normalize_temperature(value, unit):
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise NormalizationError(f"Valeur température invalide : {value}")

    if unit is None:
        unit = "C"

    unit = unit.strip()

    if unit == "C":
        return round(value, 2), "C"

    elif unit == "F":
        celsius = (value - 32) * 5 / 9
        return round(celsius, 2), "C"

    elif unit == "K":
        celsius = value - 273.15
        return round(celsius, 2), "C"

    raise NormalizationError(f"Unité température non supportée : {unit}")


def normalize_humidity(value, unit):
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise NormalizationError(f"Valeur humidité invalide : {value}")

    if unit is None:
        unit = "%"

    unit = unit.strip()

    if unit == "%":
        return round(value, 2), "%"

    elif unit == "ratio":
        return round(value * 100, 2), "%"

    raise NormalizationError(f"Unité humidité non supportée : {unit}")


def normalize_co2(value, unit):
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise NormalizationError(f"Valeur CO2 invalide : {value}")

    if unit is None:
        unit = "ppm"

    unit = unit.strip()

    if unit == "ppm":
        return round(value, 2), "ppm"

    raise NormalizationError(f"Unité CO2 non supportée : {unit}")


def normalize_smoke(value, unit):
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise NormalizationError(f"Valeur smoke invalide : {value}")

    if unit is None:
        unit = "ppm"

    unit = unit.strip()

    if unit == "ppm":
        return round(value, 2), "ppm"

    raise NormalizationError(f"Unité smoke non supportée : {unit}")


def normalize_motion(value, unit):
    """
    On normalise motion en :
    1 = mouvement détecté
    0 = pas de mouvement
    unité = state
    """

    if isinstance(value, bool):
        return int(value), "state"

    if isinstance(value, (int, float)):
        return (1 if value else 0), "state"

    if isinstance(value, str):
        v = value.strip().lower()

        if v in ["1", "true", "on", "motion", "detected", "yes", "active"]:
            return 1, "state"

        if v in ["0", "false", "off", "none", "no_motion", "no", "inactive"]:
            return 0, "state"

    raise NormalizationError(f"Valeur motion non supportée : {value}")