# ml_engine/trust_validation.py
"""
Banc de validation Trust Score V1 (sans MQTT / sans Django ORM).

Scénarios labellisés multi-types (température, humidité, CO2).
"""
from __future__ import annotations

from datetime import datetime, timedelta

import numpy as np

from . import trust_rules as TR
from .trust_scoring import score_window_rules


def _timestamps(n, freq_seconds=5.0, start=None, gaps=None):
    """gaps: dict index -> seconds extra before that point."""
    gaps = gaps or {}
    start = start or datetime(2026, 1, 1, 12, 0, 0)
    ts = [start]
    for i in range(1, n):
        step = freq_seconds + float(gaps.get(i, 0.0))
        ts.append(ts[-1] + timedelta(seconds=step))
    return ts


def make_labeled_scenarios(n=40, seed=42):
    """Retourne dict scenario -> {values, timestamps, expected_status, sensor_type, peer_mean}."""
    rng = np.random.default_rng(seed)
    base_ts = _timestamps(n, freq_seconds=5.0)

    scenarios = {}

    # —— Température ——
    scenarios["temp_normal"] = {
        "values": (22.0 + rng.normal(0, 0.25, n)).tolist(),
        "timestamps": base_ts,
        "sensor_type": "temperature",
        "peer_mean": None,
        "expected_status": "reliable",
    }
    scenarios["temp_stuck"] = {
        "values": [21.0] * n,
        "timestamps": base_ts,
        "sensor_type": "temperature",
        "peer_mean": None,
        "expected_status": "suspect",
    }
    noisy_t = 22.0 + rng.normal(0, 0.3, n)
    noisy_t[n - 3] = 22.0 + TR.TRUST_NOISE_ABS_DELTA_BY_TYPE["temperature"] + 3
    scenarios["temp_noisy"] = {
        "values": noisy_t.tolist(),
        "timestamps": base_ts,
        "sensor_type": "temperature",
        "peer_mean": None,
        "expected_status": "suspect",
    }
    scenarios["temp_gap_hard"] = {
        "values": (22.0 + rng.normal(0, 0.2, n)).tolist(),
        "timestamps": _timestamps(
            n, freq_seconds=5.0, gaps={n - 1: TR.TRUST_GAP_HARD_SECONDS + 10}
        ),
        "sensor_type": "temperature",
        "peer_mean": None,
        "expected_status": "suspect",
    }
    oor_t = (22.0 + rng.normal(0, 0.2, n)).tolist()
    oor_t[-1] = 95.0
    scenarios["temp_out_of_range"] = {
        "values": oor_t,
        "timestamps": base_ts,
        "sensor_type": "temperature",
        "peer_mean": None,
        "expected_status": "suspect",
    }
    peer_soft, peer_hard = TR.TRUST_PEER_DELTA_BY_TYPE["temperature"]
    scenarios["temp_peer_bad"] = {
        "values": (22.0 + rng.normal(0, 0.2, n)).tolist(),
        "timestamps": base_ts,
        "sensor_type": "temperature",
        "peer_mean": 22.0 + peer_hard + 2,
        "expected_status": "suspect",
    }

    # —— Humidité ——
    scenarios["hum_normal"] = {
        "values": (45.0 + rng.normal(0, 0.8, n)).tolist(),
        "timestamps": base_ts,
        "sensor_type": "humidity",
        "peer_mean": None,
        "expected_status": "reliable",
    }
    scenarios["hum_stuck"] = {
        "values": [48.0] * n,
        "timestamps": base_ts,
        "sensor_type": "humidity",
        "peer_mean": None,
        "expected_status": "suspect",
    }
    oor_h = (50.0 + rng.normal(0, 0.5, n)).tolist()
    oor_h[-1] = 150.0  # hors plage 0–100
    scenarios["hum_out_of_range"] = {
        "values": oor_h,
        "timestamps": base_ts,
        "sensor_type": "humidity",
        "peer_mean": None,
        "expected_status": "suspect",
    }

    # —— CO2 ——
    scenarios["co2_normal"] = {
        "values": (650.0 + rng.normal(0, 12.0, n)).tolist(),
        "timestamps": base_ts,
        "sensor_type": "co2",
        "peer_mean": None,
        "expected_status": "reliable",
    }
    # pic > seuil bruit CO2 (150 ppm)
    noisy_c = 650.0 + rng.normal(0, 10.0, n)
    noisy_c[-1] = noisy_c[-2] + TR.TRUST_NOISE_ABS_DELTA_BY_TYPE["co2"] + 30
    scenarios["co2_noisy"] = {
        "values": noisy_c.tolist(),
        "timestamps": base_ts,
        "sensor_type": "co2",
        "peer_mean": None,
        "expected_status": "suspect",
    }
    oor_c = (800.0 + rng.normal(0, 15.0, n)).tolist()
    oor_c[-1] = 50.0  # < 300 ppm
    scenarios["co2_out_of_range"] = {
        "values": oor_c,
        "timestamps": base_ts,
        "sensor_type": "co2",
        "peer_mean": None,
        "expected_status": "suspect",
    }

    return scenarios


def evaluate_scenarios(scenarios=None, window=None):
    """Évalue le statut final (fenêtre complète) vs label. Retourne report dict."""
    scenarios = scenarios or make_labeled_scenarios()
    window = window or TR.TRUST_WINDOW_SIZE
    rows = []
    ok = 0
    for name, sc in scenarios.items():
        values = sc["values"][-window:]
        timestamps = sc["timestamps"][-window:]
        trust = score_window_rules(
            values,
            timestamps=timestamps,
            sensor_type=sc["sensor_type"],
            peer_mean=sc.get("peer_mean"),
        )
        expected = sc["expected_status"]
        if expected == "suspect":
            passed = trust["status"] in ("suspect", "offline")
        elif expected == "reliable":
            passed = trust["status"] == "reliable"
        else:
            passed = trust["status"] == expected

        if passed:
            ok += 1
        rows.append(
            {
                "scenario": name,
                "sensor_type": sc["sensor_type"],
                "expected": expected,
                "got": trust["status"],
                "score": trust["score"],
                "reasons": ",".join(trust["reasons"]),
                "pass": passed,
            }
        )

    total = len(rows)
    accuracy = 100.0 * ok / total if total else 0.0
    by_type = {}
    for r in rows:
        st = r["sensor_type"]
        by_type.setdefault(st, {"ok": 0, "total": 0})
        by_type[st]["total"] += 1
        if r["pass"]:
            by_type[st]["ok"] += 1
    for st, d in by_type.items():
        d["accuracy"] = 100.0 * d["ok"] / d["total"] if d["total"] else 0.0

    return {
        "rows": rows,
        "passed": ok,
        "total": total,
        "accuracy": accuracy,
        "by_type": by_type,
        "valid_100": accuracy == 100.0,
    }


def assert_trust_valid_100():
    report = evaluate_scenarios()
    if not report["valid_100"]:
        fails = [r for r in report["rows"] if not r["pass"]]
        raise AssertionError(f"Trust validation failed: {fails}")
    return report


if __name__ == "__main__":
    rep = evaluate_scenarios()
    print(f"accuracy={rep['accuracy']:.1f}% ({rep['passed']}/{rep['total']})")
    for st, d in rep["by_type"].items():
        print(f"  {st}: {d['ok']}/{d['total']} = {d['accuracy']:.0f}%")
    for r in rep["rows"]:
        mark = "OK" if r["pass"] else "FAIL"
        print(f"  [{mark}] {r['scenario']:20s} {r['got']:8s} score={r['score']} {r['reasons']}")
    if not rep["valid_100"]:
        raise SystemExit(1)
