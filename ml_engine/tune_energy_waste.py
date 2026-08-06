"""
Axe 3 — Sélection d'architecture du GRU multi-tâches.

Chaque configuration est évaluée sur plusieurs jeux de données simulés
(graines différentes) : une architecture qui ne gagne que sur une graine n'est
pas retenue. Le classement suit le critère de sélection du champion, dominé par
le F1 sur les débuts d'épisode.

Usage :
    py -3.11 -m ml_engine.tune_energy_waste
"""
from __future__ import annotations

import json
import statistics
import time

from .energy_waste import _champion_score, build_source_dataset, group_time_split
from .energy_waste_dl import train_gru_bundle

CANDIDATES = [
    {"name": "h96_l2", "hidden_size": 96, "num_layers": 2, "learning_rate": 1.5e-3,
     "loss_weights": {"temp": 0.5, "occ": 0.3}},
    {"name": "h128_l2", "hidden_size": 128, "num_layers": 2, "learning_rate": 1e-3,
     "loss_weights": {"temp": 0.35, "occ": 0.25}},
]
SEEDS = [42, 1337]


def _row(name, seed, metrics, seconds):
    onset = metrics.get("waste_onset") or {}
    ant = metrics.get("anticipation", {})
    return {
        "name": name,
        "seed": seed,
        "score": round(_champion_score(metrics), 4),
        "f1": metrics["waste"]["f1"],
        "f1_onset": onset.get("f1"),
        "pr_auc": metrics["waste"]["pr_auc"],
        "val_onset_pr_auc": metrics.get("val_onset_pr_auc"),
        "lead_mean_min": ant.get("lead_mean_min"),
        "anticipated_pct": ant.get("anticipated_pct"),
        "temp_mae": metrics.get("temp_mae"),
        "occ_mae": metrics.get("occ_mae"),
        "threshold": metrics.get("threshold"),
        "best_epoch": metrics.get("best_epoch"),
        "epochs_run": metrics.get("epochs_run"),
        "params": metrics.get("params"),
        "seconds": round(seconds, 1),
    }


def run(n_hours: int = 24 * 28, n_rooms: int = 4, epochs: int = 50):
    rows = []
    for seed in SEEDS:
        frame, seq, info = build_source_dataset(
            source="sim", n_hours=n_hours, n_rooms=n_rooms, seed=seed
        )
        split = group_time_split(frame)
        print(f"\n--- graine {seed} : {info['rows']} fenêtres, "
              f"{info['positive_rate']:.1%} positifs, {split.sizes()}", flush=True)

        for cfg in CANDIDATES:
            params = {k: v for k, v in cfg.items() if k != "name"}
            started = time.time()
            _, metrics = train_gru_bundle(
                frame, seq, split=split, epochs=epochs, patience=12, save=False, **params
            )
            rows.append(_row(cfg["name"], seed, metrics, time.time() - started))
            print(json.dumps(rows[-1], ensure_ascii=False), flush=True)

    print("\n=== CLASSEMENT (moyenne sur les graines) ===", flush=True)
    summary = []
    for cfg in CANDIDATES:
        mine = [r for r in rows if r["name"] == cfg["name"]]
        summary.append(
            {
                "name": cfg["name"],
                "score_mean": round(statistics.fmean(r["score"] for r in mine), 4),
                "f1_mean": round(statistics.fmean(r["f1"] for r in mine), 4),
                "f1_onset_mean": round(statistics.fmean(r["f1_onset"] or 0 for r in mine), 4),
                "lead_mean": round(statistics.fmean(r["lead_mean_min"] or 0 for r in mine), 1),
                "temp_mae_mean": round(statistics.fmean(r["temp_mae"] or 0 for r in mine), 4),
                "score_spread": round(
                    max(r["score"] for r in mine) - min(r["score"] for r in mine), 4
                ),
            }
        )
    summary.sort(key=lambda s: s["score_mean"], reverse=True)
    for rank, s in enumerate(summary, 1):
        print(
            f"{rank}. {s['name']:10s} score={s['score_mean']:.4f} "
            f"(écart {s['score_spread']:.4f})  F1={s['f1_mean']:.4f}  "
            f"F1_onset={s['f1_onset_mean']:.4f}  délai={s['lead_mean']} min  "
            f"MAE_T={s['temp_mae_mean']}",
            flush=True,
        )
    return rows, summary


if __name__ == "__main__":
    run()
