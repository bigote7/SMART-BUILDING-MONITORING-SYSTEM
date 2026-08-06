"""
Simulateur thermique orienté gaspillage énergétique (axe 3, phase H).

Complète `realistic_data.generate_realistic_room` (phase G) par un modèle
physique explicite : température extérieure saisonnière, consigne CVC,
inertie du bâti, apports d'occupation et scénarios de défaillance
(« thermostat oublié », « réduit de nuit non appliqué », « dérive passive »).

Objectif : produire des épisodes de gaspillage (pièce vide + T > seuil) dont
l'apparition est *anticipable* à partir de l'historique multi-capteurs, avec
des quasi-épisodes (montée en température sans franchissement du seuil) pour
que la tâche ne soit pas triviale.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta

import numpy as np

# Archétypes de pièces : plages d'ouverture et intensité d'occupation.
ROOM_ARCHETYPES = {
    "office": {
        "open_hours": (8.0, 18.0),
        "workdays": (0, 1, 2, 3, 4),
        "occupancy_p": 0.80,
        "occupant_gain": 0.55,
        "co2_peak": 350.0,
        "thermal_inertia": 0.93,
    },
    "meeting": {
        "open_hours": (9.0, 17.5),
        "workdays": (0, 1, 2, 3, 4),
        "occupancy_p": 0.45,
        "occupant_gain": 0.95,
        "co2_peak": 620.0,
        "thermal_inertia": 0.90,
    },
    "classroom": {
        "open_hours": (8.5, 17.0),
        "workdays": (0, 1, 2, 3, 4),
        "occupancy_p": 0.70,
        "occupant_gain": 1.20,
        "co2_peak": 780.0,
        "thermal_inertia": 0.91,
    },
    "openspace": {
        "open_hours": (7.5, 19.0),
        "workdays": (0, 1, 2, 3, 4),
        "occupancy_p": 0.88,
        "occupant_gain": 0.70,
        "co2_peak": 480.0,
        "thermal_inertia": 0.95,
    },
}

COMFORT_BAND = (21.5, 23.5)  # bande maintenue pendant les heures d'ouverture
SETBACK_BAND = (18.0, 28.0)  # hors ouverture : chauffage anti-gel, pas de froid
COMFORT_SETPOINT = 22.0
# Gains normalisés : multipliés par la réactivité (1 - inertie) de la pièce.
# Pour un bureau (inertie 0.93) → rappel CVC ≈ 0.21/pas (τ ≈ 25 min) et
# couplage extérieur ≈ 0.042/pas (τ ≈ 2 h), ordres de grandeur réalistes.
K_HVAC = 3.0
K_ENV = 0.6


@dataclass
class EnergyRoomSeries:
    """Série multi-capteurs + état CVC latent (non observable par le modèle)."""

    timestamps: list
    temperature: np.ndarray
    humidity: np.ndarray
    co2: np.ndarray
    motion: np.ndarray
    outdoor: np.ndarray
    setpoint: np.ndarray
    hvac_on: np.ndarray
    scenario: list
    room_type: str = "office"
    step_minutes: int = 5
    fault_labels: dict = field(default_factory=dict)


def _outdoor_profile(timestamps, rng, season_span_days=45.0, warm_bias=3.0,
                     season_phase=0.0):
    """Extérieur = tendance saisonnière lente + cycle diurne + aléa météo."""
    n = len(timestamps)
    t0 = timestamps[0]
    days = np.array([(ts - t0).total_seconds() / 86400.0 for ts in timestamps])
    hours = np.array([ts.hour + ts.minute / 60.0 for ts in timestamps])

    season = 17.5 + warm_bias + 5.5 * np.sin(
        2 * np.pi * days / season_span_days + season_phase
    )
    diurnal = 4.8 * np.sin(2 * np.pi * (hours - 15.0) / 24.0)

    # Aléa météo : processus à retour à la moyenne (écart-type ≈ 1.5 °C,
    # temps de corrélation ≈ 16 h) plutôt qu'une marche aléatoire divergente.
    phi, sigma = 0.995, 0.15
    weather = np.zeros(n)
    for i in range(1, n):
        weather[i] = phi * weather[i - 1] + rng.normal(0, sigma)
    return season + diurnal + weather


def _solar_gain(hours, rng):
    """Apport solaire diurne (0 la nuit), atténué aléatoirement (nébulosité)."""
    raw = np.clip(np.sin(np.pi * (hours - 7.0) / 12.0), 0, None)
    cloud = np.clip(rng.normal(0.75, 0.2, len(hours)), 0.2, 1.0)
    return 1.6 * raw * cloud


def _is_open(ts, open_hours, workdays):
    h = ts.hour + ts.minute / 60.0
    return ts.weekday() in workdays and open_hours[0] <= h < open_hours[1]


def generate_energy_room(
    n_hours: int = 24 * 28,
    step_minutes: int = 5,
    seed: int = 42,
    room_type: str = "office",
    p_thermostat_forgotten: float = 0.20,
    p_weekend_setback_fail: float = 0.18,
    motion_dropout: float = 0.10,
    faults: bool = False,
    start: datetime | None = None,
    season_phase: float | None = None,
) -> EnergyRoomSeries:
    """
    Simule une pièce sur `n_hours` avec scénarios de gaspillage énergétique.

    Scénarios injectés (tirés jour par jour) :
      - `thermostat_forgotten` : consigne haute maintenue après la fermeture ;
      - `weekend_setback_fail` : réduit de week-end non appliqué ;
      - `passive_drift`        : CVC coupé mais extérieur chaud, dérive lente.
    """
    cfg = ROOM_ARCHETYPES.get(room_type, ROOM_ARCHETYPES["office"])
    rng = np.random.default_rng(seed)
    n = max(64, int(n_hours * 60 / step_minutes))
    start = start or datetime(2026, 1, 5, 0, 0, 0)  # un lundi
    timestamps = [start + timedelta(minutes=step_minutes * i) for i in range(n)]
    hours = np.array([ts.hour + ts.minute / 60.0 for ts in timestamps])

    # Phase saisonnière tirée au sort : deux pièces simulées ne traversent pas
    # la même portion de saison, ce qui évite que le segment de test de chaque
    # pièce tombe systématiquement sur la période la plus chaude.
    outdoor = _outdoor_profile(
        timestamps,
        rng,
        warm_bias=rng.uniform(0.5, 3.5),
        season_phase=(
            season_phase if season_phase is not None else rng.uniform(0, 2 * np.pi)
        ),
    )
    solar = _solar_gain(hours, rng)

    # Tirage des défaillances : une décision par journée calendaire.
    day_keys = sorted({ts.date() for ts in timestamps})
    day_state = {}
    for day in day_keys:
        weekend = day.weekday() >= 5
        if weekend:
            failed = rng.random() < p_weekend_setback_fail
            day_state[day] = "weekend_setback_fail" if failed else "normal"
        else:
            failed = rng.random() < p_thermostat_forgotten
            day_state[day] = "thermostat_forgotten" if failed else "normal"
    # Consigne dérivée tirée par jour défaillant (intensité variable).
    day_setpoint = {
        day: COMFORT_SETPOINT + rng.uniform(3.2, 6.0) for day in day_keys
    }

    temperature = np.zeros(n)
    humidity = np.zeros(n)
    co2 = np.zeros(n)
    motion = np.zeros(n)
    setpoint = np.zeros(n)
    hvac_on = np.zeros(n, dtype=int)
    scenario = ["normal"] * n

    inertia = float(cfg["thermal_inertia"])
    temperature[0] = COMFORT_SETPOINT + rng.normal(0, 0.4)
    co2[0] = 430.0

    for i, ts in enumerate(timestamps):
        day = ts.date()
        state = day_state[day]
        open_now = _is_open(ts, cfg["open_hours"], cfg["workdays"])

        # Occupation réelle puis capteur de présence (avec ratés).
        if open_now:
            occupied = rng.random() < cfg["occupancy_p"]
        elif ts.weekday() < 5 and 19.0 <= hours[i] < 20.5:
            occupied = rng.random() < 0.08  # passage ménage
        else:
            occupied = rng.random() < 0.01
        motion[i] = float(occupied and rng.random() > motion_dropout)

        # Bande de régulation : confort en ouverture, repli sinon, dérivée si panne.
        if open_now:
            band = COMFORT_BAND
        elif state == "thermostat_forgotten" and hours[i] >= cfg["open_hours"][1]:
            sp = day_setpoint[day]
            band = (sp - 0.3, sp + 0.3)
            scenario[i] = "thermostat_forgotten"
        elif state == "weekend_setback_fail":
            sp = day_setpoint[day]
            band = (sp - 0.3, sp + 0.3)
            scenario[i] = "weekend_setback_fail"
        else:
            band = SETBACK_BAND
        setpoint[i] = 0.5 * (band[0] + band[1]) if band != SETBACK_BAND else band[0]

        if i == 0:
            continue

        prev = temperature[i - 1]
        # Régulateur à bande morte : rappel uniquement hors de la bande.
        if prev < band[0]:
            drive = K_HVAC * (band[0] - prev)
        elif prev > band[1]:
            drive = K_HVAC * (band[1] - prev)
        else:
            drive = 0.0
        hvac_on[i] = int(drive != 0.0)

        # Réactivité thermique : plus l'inertie est forte, plus la pièce est lente.
        responsiveness = 1.0 - inertia
        k_env = K_ENV
        # Rafraîchissement nocturne libre : possible seulement si l'extérieur
        # est plus froid que la pièce (physique, non stochastique).
        free_cooling = (
            band == SETBACK_BAND and prev > 24.0 and outdoor[i] < prev - 1.0
        )
        if free_cooling:
            k_env = K_ENV * 2.5
        env = k_env * (outdoor[i] - prev)
        gain = cfg["occupant_gain"] * motion[i] * 0.25 + solar[i] * 0.12
        temperature[i] = (
            prev
            + responsiveness * (drive + env + gain)
            + rng.normal(0, 0.05)
        )
        if (
            scenario[i] == "normal"
            and not hvac_on[i]
            and outdoor[i] > prev + 2.0
            and motion[i] == 0
        ):
            scenario[i] = "passive_drift"

        co2[i] = max(
            390.0,
            0.87 * co2[i - 1]
            + 0.13 * (420.0 + cfg["co2_peak"] * motion[i])
            + rng.normal(0, 7.0),
        )
        humidity[i] = float(
            np.clip(
                48.0 - 0.45 * (temperature[i] - 22.0) + 2.5 * motion[i] + rng.normal(0, 0.7),
                20.0,
                92.0,
            )
        )

    humidity[0] = float(np.clip(48.0 - 0.45 * (temperature[0] - 22.0), 20, 92))

    fault_labels = {k: [None] * n for k in ("temperature", "humidity", "co2", "motion")}
    if faults and n > 200:
        # Capteur bloqué ~1 h puis trou de mesure ~45 min (interaction Trust).
        span = max(1, int(60 / step_minutes))
        i0 = int(n * 0.42)
        stuck = float(temperature[i0])
        for j in range(i0, min(i0 + span, n)):
            temperature[j] = stuck
            fault_labels["temperature"][j] = "stuck"
        i1 = int(n * 0.71)
        for j in range(i1, min(i1 + max(1, int(45 / step_minutes)), n)):
            fault_labels["temperature"][j] = "gap"

    return EnergyRoomSeries(
        timestamps=timestamps,
        temperature=temperature,
        humidity=humidity,
        co2=co2,
        motion=motion,
        outdoor=outdoor,
        setpoint=setpoint,
        hvac_on=hvac_on,
        scenario=scenario,
        room_type=room_type,
        step_minutes=step_minutes,
        fault_labels=fault_labels,
    )


def energy_series_to_dataframe(series: EnergyRoomSeries):
    """DataFrame observable + colonnes latentes (diagnostic, jamais en features)."""
    import pandas as pd

    return pd.DataFrame(
        {
            "timestamp": series.timestamps,
            "temperature": series.temperature,
            "humidity": series.humidity,
            "co2": series.co2,
            "motion": series.motion,
            "outdoor_latent": series.outdoor,
            "setpoint_latent": series.setpoint,
            "hvac_on_latent": series.hvac_on,
            "scenario_latent": series.scenario,
            "room_type": series.room_type,
            "temperature_fault": series.fault_labels.get(
                "temperature", [None] * len(series.timestamps)
            ),
        }
    )
