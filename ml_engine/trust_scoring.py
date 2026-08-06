# ml_engine/trust_scoring.py
"""Trust Score V1 — logique pure (sans Django). Lab Jupyter = prod MQTT."""
from statistics import pstdev

from .trust_rules import (
    TRUST_CONTINUOUS_TYPES,
    TRUST_GAP_HARD_PENALTY,
    TRUST_GAP_HARD_SECONDS,
    TRUST_GAP_SOFT_PENALTY,
    TRUST_GAP_SOFT_SECONDS,
    TRUST_METHOD,
    TRUST_MIN_POINTS,
    TRUST_NOISE_ABS_DELTA,
    TRUST_NOISE_ABS_DELTA_BY_TYPE,
    TRUST_NOISE_LOOKBACK,
    TRUST_NOISE_PENALTY,
    TRUST_PEER_DELTA_BY_TYPE,
    TRUST_PEER_DELTA_HARD,
    TRUST_PEER_DELTA_SOFT,
    TRUST_PEER_HARD_PENALTY,
    TRUST_PEER_SOFT_PENALTY,
    TRUST_RANGE_BY_TYPE,
    TRUST_RANGE_PENALTY,
    TRUST_RELIABLE_MIN,
    TRUST_SCORE_MAX,
    TRUST_STUCK_PENALTY,
    TRUST_STUCK_STD_MAX,
    TRUST_SUSPECT_MIN,
)


def score_to_status(score):
    if score >= TRUST_RELIABLE_MIN:
        return "reliable"
    if score >= TRUST_SUSPECT_MIN:
        return "suspect"
    return "offline"


def status_label(status):
    return {
        "reliable": "Fiable",
        "suspect": "Suspect",
        "offline": "Hors service",
    }.get(status, status)


def _penalty_stuck(values, sensor_type, reasons):
    if sensor_type not in TRUST_CONTINUOUS_TYPES:
        return 0
    if len(values) < TRUST_MIN_POINTS:
        return 0
    std = pstdev(values) if len(values) > 1 else 0.0
    if std <= TRUST_STUCK_STD_MAX:
        reasons.append("stuck")
        return TRUST_STUCK_PENALTY
    return 0


def _penalty_noise(values, sensor_type, reasons):
    if sensor_type not in TRUST_CONTINUOUS_TYPES:
        return 0
    if len(values) < 2:
        return 0
    max_delta = TRUST_NOISE_ABS_DELTA_BY_TYPE.get(sensor_type, TRUST_NOISE_ABS_DELTA)
    deltas = [abs(values[i] - values[i - 1]) for i in range(1, len(values))]
    recent = deltas[-TRUST_NOISE_LOOKBACK:]
    if max(recent) >= max_delta:
        reasons.append("high_noise")
        return TRUST_NOISE_PENALTY
    return 0


def _penalty_gap_seconds(gap_seconds, reasons):
    if gap_seconds is None:
        return 0
    if gap_seconds >= TRUST_GAP_HARD_SECONDS:
        reasons.append("desync_hard")
        return TRUST_GAP_HARD_PENALTY
    if gap_seconds >= TRUST_GAP_SOFT_SECONDS:
        reasons.append("desync_soft")
        return TRUST_GAP_SOFT_PENALTY
    return 0


def _penalty_range(value, sensor_type, reasons):
    bounds = TRUST_RANGE_BY_TYPE.get(sensor_type)
    if not bounds:
        return 0
    low, high = bounds
    if value < low or value > high:
        reasons.append("out_of_range")
        return TRUST_RANGE_PENALTY
    return 0


def _penalty_peer_mean(current_value, peer_mean, sensor_type, reasons):
    if peer_mean is None:
        return 0
    if sensor_type not in TRUST_CONTINUOUS_TYPES:
        return 0
    soft_delta, hard_delta = TRUST_PEER_DELTA_BY_TYPE.get(
        sensor_type, (TRUST_PEER_DELTA_SOFT, TRUST_PEER_DELTA_HARD)
    )
    delta = abs(current_value - peer_mean)
    if delta >= hard_delta:
        reasons.append("peer_inconsistency")
        return TRUST_PEER_HARD_PENALTY
    if delta >= soft_delta:
        reasons.append("peer_drift")
        return TRUST_PEER_SOFT_PENALTY
    return 0


def score_window_rules(values, timestamps=None, sensor_type="temperature", peer_mean=None):
    """
    Trust Score pur — même fonction pour lab Jupyter et pipeline MQTT.

    values : fenêtre chronologique (dernier = mesure courante)
    timestamps : optionnel (gap)
    peer_mean : moyenne pairs même pièce, ou None
    """
    reasons = []
    if not values:
        return {
            "score": 0,
            "status": "offline",
            "status_label": status_label("offline"),
            "reasons": ["no_data"],
            "is_reliable": False,
            "method": TRUST_METHOD,
        }

    score = TRUST_SCORE_MAX
    current = float(values[-1])
    gap_seconds = None
    if timestamps is not None and len(timestamps) >= 2:
        gap_seconds = (timestamps[-1] - timestamps[-2]).total_seconds()

    score -= _penalty_gap_seconds(gap_seconds, reasons)
    score -= _penalty_stuck(values, sensor_type, reasons)
    score -= _penalty_noise(values, sensor_type, reasons)
    score -= _penalty_range(current, sensor_type, reasons)
    score -= _penalty_peer_mean(current, peer_mean, sensor_type, reasons)

    score = max(0, min(TRUST_SCORE_MAX, int(round(score))))
    status = score_to_status(score)
    return {
        "score": score,
        "status": status,
        "status_label": status_label(status),
        "reasons": reasons,
        "is_reliable": status == "reliable",
        "method": TRUST_METHOD,
    }
