class ValidationErrorSensor(Exception):
    pass


def validate_sensor_value(sensor_type, value):
    if sensor_type == "temperature":
        validate_temperature(value)

    elif sensor_type == "humidity":
        validate_humidity(value)

    elif sensor_type == "co2":
        validate_co2(value)

    elif sensor_type == "smoke":
        validate_smoke(value)

    elif sensor_type == "motion":
        validate_motion(value)

    elif sensor_type == "light":
        validate_light(value)

    elif sensor_type == "water_flow":
        validate_water_flow(value)


def validate_temperature(value):
    if value < -20 or value > 60:
        raise ValidationErrorSensor(f"Température hors plage réaliste : {value}")


def validate_humidity(value):
    if value < 0 or value > 100:
        raise ValidationErrorSensor(f"Humidité hors plage réaliste : {value}")


def validate_co2(value):
    if value < 0 or value > 5000:
        raise ValidationErrorSensor(f"CO2 hors plage réaliste : {value}")


def validate_smoke(value):
    if value < 0 or value > 5000:
        raise ValidationErrorSensor(f"Smoke hors plage réaliste : {value}")


def validate_motion(value):
    if value not in [0, 1]:
        raise ValidationErrorSensor(f"Motion invalide : {value}")


def validate_light(value):
    if value < 0 or value > 100000:
        raise ValidationErrorSensor(f"Luminosité hors plage réaliste : {value}")


def validate_water_flow(value):
    if value < 0 or value > 100:
        raise ValidationErrorSensor(f"Débit d’eau hors plage réaliste : {value}")