"""Entraîne Trust V2 (Isolation Forest) pour température, humidité et CO2."""
from __future__ import annotations

import os
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(PROJECT_ROOT))
os.chdir(PROJECT_ROOT)
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "smart_building.settings")
os.environ["DJANGO_ALLOW_ASYNC_UNSAFE"] = "true"

import django
from django.apps import apps as django_apps

if not django_apps.ready:
    django.setup()

import pandas as pd

from ml_engine.trust_v2 import (
    FEATURE_COLS,
    SENSOR_TYPE_CONFIG,
    WINDOW,
    agreement_rate,
    apply_v2,
    build_multi_room_features,
    discover_keti_rooms,
    load_keti_series,
    model_path_for_type,
    save_bundle,
    synthetic_checks,
    train_isolation_forest,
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


def train_one_type(keti: Path, sensor_type: str) -> dict:
    cfg = SENSOR_TYPE_CONFIG[sensor_type]
    sensor_file = cfg["sensor_file"]
    spike_delta = cfg["spike_delta"]
    model_path = model_path_for_type(sensor_type)

    rooms = discover_keti_rooms(keti, sensor_file=sensor_file)
    if len(rooms) < 4:
        print(f"[{sensor_type}] pas assez de salles ({len(rooms)}) — skip")
        return {"sensor_type": sensor_type, "ok": False, "reason": "too_few_rooms"}

    train_rooms = rooms[:20]
    holdout_rooms = rooms[20:28] if len(rooms) > 20 else rooms[-max(2, len(rooms) // 4) :]
    print(f"\n=== {sensor_type.upper()} ===")
    print(f"fichier={sensor_file} | train={len(train_rooms)} | holdout={len(holdout_rooms)}")

    train_feat = build_multi_room_features(
        keti,
        train_rooms,
        sensor_file=sensor_file,
        sensor_type=sensor_type,
        step=90,
        max_rows_per_room=800,
    )
    hold_feat = build_multi_room_features(
        keti,
        holdout_rooms,
        sensor_file=sensor_file,
        sensor_type=sensor_type,
        step=90,
        max_rows_per_room=500,
    )
    if train_feat.empty or hold_feat.empty:
        print(f"[{sensor_type}] features vides — skip")
        return {"sensor_type": sensor_type, "ok": False, "reason": "empty_features"}

    print(
        f"fenêtres train={len(train_feat)} | holdout={len(hold_feat)} | "
        f"reliable_train={(train_feat['v1_status'] == 'reliable').sum()}"
    )

    best = None
    for cont in (0.04, 0.05, 0.06, 0.08, 0.10, 0.12):
        bundle = train_isolation_forest(
            train_feat,
            contamination=cont,
            n_estimators=200,
            max_samples=512,
            random_state=42,
            sensor_type=sensor_type,
        )
        scored_hold = apply_v2(hold_feat, bundle)
        scored_train = apply_v2(train_feat, bundle)
        agr_h = agreement_rate(scored_hold)
        agr_t = agreement_rate(scored_train)

        ref_room = train_rooms[0]
        ref_df = load_keti_series(keti / ref_room / sensor_file)
        # colonnes possibles: ts/value
        ts_col = "ts" if "ts" in ref_df.columns else ref_df.columns[0]
        val_col = "value" if "value" in ref_df.columns else ref_df.columns[1]
        base = ref_df.tail(WINDOW)
        syn = synthetic_checks(
            bundle,
            base[val_col].to_numpy(),
            base[ts_col].tolist(),
            spike_delta=spike_delta,
        )
        score = (1.0 if syn["ok"] else 0.0) + agr_h
        print(
            f"  cont={cont:.2f} accord_train={agr_t * 100:.1f}% "
            f"accord_hold={agr_h * 100:.1f}% synth_ok={syn['ok']}"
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

    print(f"\nMeilleur [{sensor_type}] cont={best['contamination']}")
    print(f"accord train={best['agr_train'] * 100:.1f}% holdout={best['agr_hold'] * 100:.1f}%")
    print(f"synthétique: {best['syn']}")
    print("V2 holdout:\n", scored_hold["v2_status"].value_counts().to_string())
    ct = pd.crosstab(scored_hold["v1_status"], scored_hold["v2_status"])
    print("Crosstab V1×V2:\n", ct.to_string())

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
        "sensor_file": sensor_file,
        "sensor_type": sensor_type,
        "spike_delta": spike_delta,
    }
    saved_model, saved_meta = save_bundle(bundle, model_path, meta=meta)
    print(f"Modèle sauvé: {saved_model} ({saved_model.stat().st_size // 1024} KB)")
    print(f"Meta: {saved_meta}")

    ok = bool(best["syn"]["ok"]) and best["agr_hold"] >= 0.80
    print("LIVRABLE_OK" if ok else "LIVRABLE_WARN")
    return {
        "sensor_type": sensor_type,
        "ok": ok,
        "contamination": best["contamination"],
        "agreement_holdout": best["agr_hold"],
        "synthetic_ok": best["syn"]["ok"],
        "model_path": str(saved_model),
    }


def main():
    keti = find_keti_root()
    print(f"KETI={keti}")
    types = list(SENSOR_TYPE_CONFIG.keys())
    # Permet: python ml_engine/train_trust_v2.py humidity co2
    if len(sys.argv) > 1:
        types = [t for t in sys.argv[1:] if t in SENSOR_TYPE_CONFIG]
        if not types:
            raise SystemExit(f"Types invalides. Attendu: {list(SENSOR_TYPE_CONFIG)}")

    results = [train_one_type(keti, t) for t in types]
    print("\n=== RÉSUMÉ ===")
    for r in results:
        flag = "OK" if r.get("ok") else "WARN"
        print(
            f"[{flag}] {r['sensor_type']}: "
            f"hold={r.get('agreement_holdout', 0):.1%} "
            f"synth={r.get('synthetic_ok')} "
            f"path={r.get('model_path', r.get('reason'))}"
        )


if __name__ == "__main__":
    main()
