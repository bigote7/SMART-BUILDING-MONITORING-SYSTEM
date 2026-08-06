"""Entraîne Trust V2 (Isolation Forest) sur plusieurs salles KETI et sauve le modèle."""
from __future__ import annotations

import os
import sys
from pathlib import Path

import numpy as np
import pandas as pd

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
os.chdir(PROJECT_ROOT)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smart_building.settings")
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"

import django
from django.apps import apps as django_apps

if not django_apps.ready:
    django.setup()

from ml_engine.trust_v2 import (
    DEFAULT_MODEL_PATH,
    FEATURE_COLS,
    WINDOW,
    agreement_rate,
    apply_v2,
    build_multi_room_features,
    discover_keti_rooms,
    load_keti_series,
    save_bundle,
    synthetic_checks,
    train_isolation_forest,
    window_features,
)


def find_keti_root() -> Path:
    candidates = [
        PROJECT_ROOT / "data" / "KETI",
        Path(r"C:\Users\HP\Downloads\archive (1)\KETI"),
    ]
    for c in candidates:
        if c.exists():
            return c
    raise FileNotFoundError("Dossier KETI introuvable")


def main():
    keti = find_keti_root()
    rooms = discover_keti_rooms(keti)
    # Multi-salles : train ~70 %, holdout salles pour généralisation
    train_rooms = rooms[:20]
    holdout_rooms = rooms[20:28]
    print(f"KETI={keti}")
    print(f"train_rooms ({len(train_rooms)}): {train_rooms}")
    print(f"holdout_rooms ({len(holdout_rooms)}): {holdout_rooms}")

    # step=90 → assez dense sans exploser RAM/disque
    train_feat = build_multi_room_features(
        keti, train_rooms, step=90, max_rows_per_room=800
    )
    hold_feat = build_multi_room_features(
        keti, holdout_rooms, step=90, max_rows_per_room=500
    )
    print(
        f"fenêtres train={len(train_feat)} | holdout={len(hold_feat)} | "
        f"reliable_train={(train_feat['v1_status']=='reliable').sum()}"
    )

    # Calibration : d'abord tests stuck/spike OK, puis max accord holdout
    best = None
    for cont in (0.04, 0.05, 0.06, 0.08, 0.10, 0.12):
        bundle = train_isolation_forest(
            train_feat,
            contamination=cont,
            n_estimators=200,
            max_samples=512,
            random_state=42,
        )
        scored_hold = apply_v2(hold_feat, bundle)
        scored_train = apply_v2(train_feat, bundle)
        agr_h = agreement_rate(scored_hold)
        agr_t = agreement_rate(scored_train)

        ref_room = train_rooms[0]
        ref_df = load_keti_series(keti / ref_room / "temperature.csv")
        base = ref_df.tail(WINDOW)
        syn = synthetic_checks(
            bundle,
            base["value"].to_numpy(),
            base["ts"].tolist(),
        )
        # Priorité absolue aux tests synthétiques
        score = (1.0 if syn["ok"] else 0.0) + agr_h
        print(
            f"  cont={cont:.2f} accord_train={agr_t*100:.1f}% "
            f"accord_hold={agr_h*100:.1f}% synth_ok={syn['ok']}"
        )
        row = {
            "contamination": cont,
            "bundle": bundle,
            "agr_hold": agr_h,
            "agr_train": agr_t,
            "syn": syn,
            "score": score,
        }
        if best is None or score > best["score"]:
            best = row

    bundle = best["bundle"]
    scored_hold = apply_v2(hold_feat, bundle)
    scored_train = apply_v2(train_feat, bundle)

    # Distribution V2
    print("\n=== Meilleur modèle ===")
    print(f"contamination={best['contamination']}")
    print(f"accord train={best['agr_train']*100:.1f}%")
    print(f"accord holdout={best['agr_hold']*100:.1f}%")
    print(f"synthétique: {best['syn']}")
    print("V2 holdout:\n", scored_hold["v2_status"].value_counts().to_string())
    print("V1 holdout:\n", scored_hold["v1_status"].value_counts().to_string())

    # Matrice d'accord
    ct = pd.crosstab(scored_hold["v1_status"], scored_hold["v2_status"])
    print("\nCrosstab V1×V2 (holdout):\n", ct.to_string())

    meta = {
        "train_rooms": train_rooms,
        "holdout_rooms": holdout_rooms,
        "n_train_windows": int(len(train_feat)),
        "n_holdout_windows": int(len(hold_feat)),
        "contamination": best["contamination"],
        "n_estimators": 200,
        "max_samples": 512,
        "agreement_train": round(best["agr_train"], 4),
        "agreement_holdout": round(best["agr_hold"], 4),
        "synthetic_ok": bool(best["syn"]["ok"]),
        "feature_cols": FEATURE_COLS,
        "sensor_file": "temperature.csv",
    }
    model_path, meta_path = save_bundle(bundle, DEFAULT_MODEL_PATH, meta=meta)
    print(f"\nModèle sauvé: {model_path} ({model_path.stat().st_size // 1024} KB)")
    print(f"Meta: {meta_path}")
    print("LIVRABLE_OK" if best["syn"]["ok"] and best["agr_hold"] >= 0.85 else "LIVRABLE_WARN")


if __name__ == "__main__":
    main()
