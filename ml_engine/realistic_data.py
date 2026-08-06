"""
Générateur de séries multi-capteurs réalistes (phase G / prérequis axe 3).

Produit température, humidité, CO2, motion avec cycles jour/semaine,
inertie thermique et pannes injectées (stuck, gap, noise) — pure Python.
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

import numpy as np


@dataclass
class GeneratedSeries:
    timestamps: list
    values: dict  # sensor_type -> list[float]
    fault_labels: dict  # sensor_type -> list[str|None]


def generate_realistic_room(
    n_hours: int = 24 * 14,
    step_minutes: int = 5,
    seed: int = 42,
    faults: bool = True,
) -> GeneratedSeries:
    """
    Génère une pièce type bureau sur n_hours, pas de step_minutes.

    Valeurs simultanées : temperature, humidity, co2, motion (0/1).
    """
    rng = np.random.default_rng(seed)
    n = int(n_hours * 60 / step_minutes)
    start = datetime(2026, 1, 5, 0, 0, 0)  # lundi
    timestamps = [start + timedelta(minutes=step_minutes * i) for i in range(n)]

    temp = np.zeros(n)
    hum = np.zeros(n)
    co2 = np.zeros(n)
    motion = np.zeros(n, dtype=float)

    t0 = 21.5
    for i, ts in enumerate(timestamps):
        wd = ts.weekday()
        h = ts.hour + ts.minute / 60.0
        # occupation bureau
        if wd < 5 and 9 <= h < 18:
            occ = 1.0 if rng.random() > 0.15 else 0.0
        elif wd < 5 and (8 <= h < 9 or 18 <= h < 19):
            occ = 1.0 if rng.random() > 0.55 else 0.0
        elif wd >= 5:
            occ = 1.0 if rng.random() > 0.97 else 0.0
        else:
            occ = 1.0 if rng.random() > 0.95 else 0.0
        motion[i] = occ

        # cycle thermique + inertie + occupation
        diurnal = 2.2 * np.sin(2 * np.pi * (h - 8) / 24.0)
        weekend_cool = -0.8 if wd >= 5 else 0.0
        occ_heat = 0.6 * occ
        noise = rng.normal(0, 0.08)
        if i == 0:
            temp[i] = t0 + diurnal + weekend_cool + occ_heat + noise
        else:
            # inertie
            target = t0 + diurnal + weekend_cool + occ_heat
            temp[i] = 0.92 * temp[i - 1] + 0.08 * target + noise

        # humidité inversée légèrement avec temp
        hum[i] = np.clip(48 - 0.4 * (temp[i] - 22) + occ * 2 + rng.normal(0, 0.6), 20, 90)

        # CO2 accumule avec occupation, se purge lentement
        base = 420.0
        if i == 0:
            co2[i] = base + occ * 80
        else:
            co2[i] = 0.88 * co2[i - 1] + 0.12 * (base + occ * 350) + rng.normal(0, 8)
            co2[i] = max(380.0, co2[i])

    fault_labels = {
        "temperature": [None] * n,
        "humidity": [None] * n,
        "co2": [None] * n,
        "motion": [None] * n,
    }

    if faults and n > 100:
        # stuck température ~2h
        i0 = n // 3
        span = max(1, int(120 / step_minutes))
        stuck_val = float(temp[i0])
        for j in range(i0, min(i0 + span, n)):
            temp[j] = stuck_val
            fault_labels["temperature"][j] = "stuck"

        # gap : nan simulé (remplacé par 0 + flag pour export)
        i1 = 2 * n // 3
        gspan = max(1, int(45 / step_minutes))
        for j in range(i1, min(i1 + gspan, n)):
            fault_labels["temperature"][j] = "gap"
            # on laisse la valeur mais label gap pour tests

        # spike CO2
        i2 = n // 2
        co2[i2] = float(co2[i2 - 1] + 280)
        fault_labels["co2"][i2] = "high_noise"

    # Scénarios « chauffage oublié » : pièce vide + T élevée (labels axe 3)
    if faults and n > 200:
        for k, day_offset in enumerate((2, 5, 9)):
            # fin de journée ~19h, vide, chauffage laisse monter T
            target_h = 19
            idxs = [
                i
                for i, ts in enumerate(timestamps)
                if ts.weekday() < 5 and ts.hour == target_h and (ts.day + ts.month) % 11 == day_offset % 11
            ]
            if not idxs:
                # repli : indices réguliers
                idxs = [min(n - 1, n // 4 + k * (n // 6))]
            i0 = idxs[0]
            span = max(3, int(90 / step_minutes))  # ~1h30
            for j in range(i0, min(i0 + span, n)):
                motion[j] = 0.0
                # rampe vers ~27.5°C
                temp[j] = float(min(28.5, 25.5 + 0.08 * (j - i0) + rng.normal(0, 0.05)))

    return GeneratedSeries(
        timestamps=timestamps,
        values={
            "temperature": temp.tolist(),
            "humidity": hum.tolist(),
            "co2": co2.tolist(),
            "motion": motion.tolist(),
        },
        fault_labels=fault_labels,
    )


def series_to_dataframe(series: GeneratedSeries):
    import pandas as pd

    data = {"timestamp": series.timestamps}
    for k, v in series.values.items():
        data[k] = v
        data[f"{k}_fault"] = series.fault_labels.get(k)
    return pd.DataFrame(data)
