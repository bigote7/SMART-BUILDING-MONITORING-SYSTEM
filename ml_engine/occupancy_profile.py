"""Occupation par pièce — densité empirique jour × heure (axe 2, pure numpy).

Sans Django. Matrices shape (7, 24) : weekday ISO (0=lundi) × hour.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np

# minimum d'observations dans le créneau pour faire confiance au profil
OCCUPANCY_MIN_SAMPLES = 8
# taux attendu en-dessous duquel une présence = anormale
OCCUPANCY_ABNORMAL_RATE = 0.08
# repli horaire fixe (legacy)
NIGHT_START_HOUR = 22
NIGHT_END_HOUR = 6


@dataclass
class OccupancyDecision:
    abnormal: bool
    mode: str  # "profile" | "fallback_night" | "insufficient_history" | "not_presence" | "trusted_skip"
    expected_rate: float | None
    sample_count: int
    message: str
    severity: str = "high"


def empty_matrices() -> tuple[np.ndarray, np.ndarray]:
    rates = np.zeros((7, 24), dtype=float)
    counts = np.zeros((7, 24), dtype=float)
    return rates, counts


def build_density_from_events(
    weekdays: list[int] | np.ndarray,
    hours: list[int] | np.ndarray,
    present: list[bool] | np.ndarray,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Agrège des observations (weekday 0-6, hour 0-23, present bool).
    rate = présent / total pour chaque créneau.
    """
    counts = np.zeros((7, 24), dtype=float)
    present_c = np.zeros((7, 24), dtype=float)
    for wd, h, p in zip(weekdays, hours, present):
        wd = int(wd) % 7
        h = int(h) % 24
        counts[wd, h] += 1
        if p:
            present_c[wd, h] += 1
    rates = np.zeros((7, 24), dtype=float)
    mask = counts > 0
    rates[mask] = present_c[mask] / counts[mask]
    return rates, counts


def rate_at(rates: np.ndarray, counts: np.ndarray, weekday: int, hour: int) -> tuple[float, int]:
    wd, h = int(weekday) % 7, int(hour) % 24
    return float(rates[wd, h]), int(counts[wd, h])


def is_night_hour(hour: int, night_start=NIGHT_START_HOUR, night_end=NIGHT_END_HOUR) -> bool:
    hour = int(hour) % 24
    return hour >= night_start or hour < night_end


def decide_presence(
    *,
    motion_value: float | int,
    weekday: int,
    hour: int,
    rates: np.ndarray | None,
    counts: np.ndarray | None,
    motion_reliable: bool = True,
    min_samples: int = OCCUPANCY_MIN_SAMPLES,
    abnormal_rate: float = OCCUPANCY_ABNORMAL_RATE,
    use_profile: bool = True,
) -> OccupancyDecision:
    """
    Décide si une présence (motion=1) est anormale pour le créneau.

    - motion non fiable → pas d'alerte (axe 1)
    - historique insuffisant → repli plage horaire nuit
    - sinon → rate attendu bas + présence = anormale
    """
    if int(motion_value) != 1:
        return OccupancyDecision(
            abnormal=False,
            mode="not_presence",
            expected_rate=None,
            sample_count=0,
            message="",
        )

    if not motion_reliable:
        return OccupancyDecision(
            abnormal=False,
            mode="trusted_skip",
            expected_rate=None,
            sample_count=0,
            message="Capteur motion non fiable — alerte sécurité non émise",
        )

    if (
        use_profile
        and rates is not None
        and counts is not None
    ):
        rate, n = rate_at(rates, counts, weekday, hour)
        if n >= min_samples:
            if rate < abnormal_rate:
                return OccupancyDecision(
                    abnormal=True,
                    mode="profile",
                    expected_rate=rate,
                    sample_count=n,
                    message=(
                        f"Présence inhabituelle (taux historique "
                        f"{rate*100:.0f}% sur ce créneau, n={n})"
                    ),
                    severity="high",
                )
            return OccupancyDecision(
                abnormal=False,
                mode="profile",
                expected_rate=rate,
                sample_count=n,
                message="",
            )
        # insufficient → fall through to night
        sample_count = n
        mode_prefix = "insufficient_history"
    else:
        sample_count = 0
        mode_prefix = "fallback_night"

    if is_night_hour(hour):
        return OccupancyDecision(
            abnormal=True,
            mode=mode_prefix if mode_prefix == "insufficient_history" else "fallback_night",
            expected_rate=None,
            sample_count=sample_count,
            message=(
                "Mouvement détecté hors horaires (repli plage nuit "
                f"{NIGHT_START_HOUR}h–{NIGHT_END_HOUR}h"
                + (f", profil n={sample_count}<{min_samples}" if sample_count else "")
                + ")"
            ),
            severity="high",
        )

    return OccupancyDecision(
        abnormal=False,
        mode=mode_prefix if sample_count else "fallback_night",
        expected_rate=None,
        sample_count=sample_count,
        message="",
    )


def matrix_to_lists(rates: np.ndarray, counts: np.ndarray) -> dict:
    return {
        "rates": rates.tolist(),
        "counts": counts.tolist(),
    }


def lists_to_matrices(data: dict) -> tuple[np.ndarray, np.ndarray]:
    rates = np.asarray(data.get("rates") or np.zeros((7, 24)), dtype=float)
    counts = np.asarray(data.get("counts") or np.zeros((7, 24)), dtype=float)
    if rates.shape != (7, 24):
        rates = np.zeros((7, 24), dtype=float)
    if counts.shape != (7, 24):
        counts = np.zeros((7, 24), dtype=float)
    return rates, counts
