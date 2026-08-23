"""Trust Score V2 — Isolation Forest (complément ML à V1 règles).

Entraînement lab (KETI multi-salles) → modèle joblib réutilisable en prod.
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Iterable

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import IsolationForest
from sklearn.preprocessing import StandardScaler

from . import trust_rules as TR
from .trust_scoring import score_window_rules

FEATURE_COLS = [
    "mean",
    "std",
    "min",
    "max",
    "range",
    "last",
    "delta_max",
    "delta_mean",
    "delta_std",
    "hour_sin",
    "hour_cos",
]

DEFAULT_MODEL_DIR = Path(__file__).resolve().parent / "artifacts"
DEFAULT_MODEL_PATH = DEFAULT_MODEL_DIR / "trust_v2_iforest.joblib"
DEFAULT_META_PATH = DEFAULT_MODEL_DIR / "trust_v2_meta.json"

# Fichiers KETI et chemins modèles par type de capteur
SENSOR_TYPE_CONFIG = {
    "temperature": {
        "sensor_file": "temperature.csv",
        "model_path": DEFAULT_MODEL_DIR / "trust_v2_iforest.joblib",
        "spike_delta": 20.0,
    },
    "humidity": {
        "sensor_file": "humidity.csv",
        "model_path": DEFAULT_MODEL_DIR / "trust_v2_iforest_humidity.joblib",
        "spike_delta": 25.0,
    },
    "co2": {
        "sensor_file": "co2.csv",
        "model_path": DEFAULT_MODEL_DIR / "trust_v2_iforest_co2.joblib",
        "spike_delta": 400.0,
    },
}

WINDOW = TR.TRUST_WINDOW_SIZE


def model_path_for_type(sensor_type: str) -> Path:
    cfg = SENSOR_TYPE_CONFIG.get(sensor_type)
    if cfg:
        return Path(cfg["model_path"])
    return DEFAULT_MODEL_DIR / f"trust_v2_iforest_{sensor_type}.joblib"


@dataclass
class TrustV2Bundle:
    scaler: StandardScaler
    model: IsolationForest
    feature_cols: list
    sensor_type: str = "temperature"
    method: str = "isolation_forest_v2"

    def transform(self, X: np.ndarray) -> np.ndarray:
        return self.scaler.transform(X)

    def predict_labels(self, X: np.ndarray) -> np.ndarray:
        """1 = normal (fiable), -1 = anomalie."""
        return self.model.predict(self.transform(X))

    def decision_scores(self, X: np.ndarray) -> np.ndarray:
        """Score brut IsolationForest (plus élevé = plus normal)."""
        return self.model.decision_function(self.transform(X))


def window_features(values: np.ndarray, timestamps) -> dict:
    """Features d'une fenêtre chronologique (dernier point = courant)."""
    values = np.asarray(values, dtype=float)
    deltas = np.abs(np.diff(values)) if len(values) > 1 else np.array([0.0])
    ts = timestamps[-1]
    if hasattr(ts, "timestamp"):
        hour = float(pd.Timestamp(ts).hour) + float(pd.Timestamp(ts).minute) / 60.0
    else:
        hour = float(pd.to_datetime(ts, unit="s", utc=True).hour)
    return {
        "mean": float(np.mean(values)),
        "std": float(np.std(values)),
        "min": float(np.min(values)),
        "max": float(np.max(values)),
        "range": float(np.max(values) - np.min(values)),
        "last": float(values[-1]),
        "delta_max": float(np.max(deltas)),
        "delta_mean": float(np.mean(deltas)),
        "delta_std": float(np.std(deltas)),
        "hour_sin": float(np.sin(2 * np.pi * hour / 24.0)),
        "hour_cos": float(np.cos(2 * np.pi * hour / 24.0)),
    }


def load_keti_series(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, header=None, names=["ts", "value"])
    df["ts"] = pd.to_datetime(df["ts"], unit="s", utc=True)
    df["value"] = pd.to_numeric(df["value"], errors="coerce")
    df = df.dropna().sort_values("ts").reset_index(drop=True)
    return df


def discover_keti_rooms(keti_root: Path, sensor_file: str = "temperature.csv") -> list[str]:
    rooms = []
    if not keti_root.exists():
        return rooms
    for d in sorted(keti_root.iterdir()):
        if d.is_dir() and (d / sensor_file).exists():
            rooms.append(d.name)
    return rooms


def build_feature_table(
    df: pd.DataFrame,
    *,
    room: str = "",
    sensor_type: str = "temperature",
    window: int = WINDOW,
    step: int = 60,
) -> pd.DataFrame:
    vals = df["value"].to_numpy(dtype=float)
    ts = df["ts"].to_list()
    rows = []
    for i in range(window, len(df), step):
        sl_v = vals[i - window : i]
        sl_t = ts[i - window : i]
        feat = window_features(sl_v, sl_t)
        v1 = score_window_rules(
            values=sl_v.tolist(),
            timestamps=sl_t,
            sensor_type=sensor_type,
        )
        feat.update(
            {
                "room": room,
                "end_ts": sl_t[-1],
                "v1_score": v1["score"],
                "v1_status": v1["status"],
                "v1_reasons": ",".join(v1.get("reasons") or []),
            }
        )
        rows.append(feat)
    return pd.DataFrame(rows)


def build_multi_room_features(
    keti_root: Path,
    rooms: Iterable[str],
    *,
    sensor_file: str = "temperature.csv",
    sensor_type: str = "temperature",
    step: int = 60,
    max_rows_per_room: int | None = None,
) -> pd.DataFrame:
    frames = []
    for room in rooms:
        path = keti_root / str(room) / sensor_file
        if not path.exists():
            continue
        df = load_keti_series(path)
        feat = build_feature_table(
            df, room=str(room), sensor_type=sensor_type, step=step
        )
        if max_rows_per_room is not None and len(feat) > max_rows_per_room:
            feat = feat.iloc[:max_rows_per_room].copy()
        frames.append(feat)
    if not frames:
        return pd.DataFrame()
    return pd.concat(frames, ignore_index=True)


def train_isolation_forest(
    feat_df: pd.DataFrame,
    *,
    feature_cols: list | None = None,
    contamination: float = 0.10,
    n_estimators: int = 200,
    max_samples: float | int | str = 512,
    random_state: int = 42,
    train_on_v1_reliable: bool = True,
    sensor_type: str = "temperature",
) -> TrustV2Bundle:
    cols = feature_cols or FEATURE_COLS
    if train_on_v1_reliable:
        train_df = feat_df[feat_df["v1_status"] == "reliable"]
        if len(train_df) < 50:
            train_df = feat_df
    else:
        train_df = feat_df

    X_train = train_df[cols].to_numpy(dtype=float)
    scaler = StandardScaler()
    X_scaled = scaler.fit_transform(X_train)

    model = IsolationForest(
        n_estimators=n_estimators,
        contamination=contamination,
        max_samples=max_samples,
        random_state=random_state,
        n_jobs=-1,
    )
    model.fit(X_scaled)
    return TrustV2Bundle(
        scaler=scaler,
        model=model,
        feature_cols=list(cols),
        sensor_type=sensor_type,
    )


def apply_v2(feat_df: pd.DataFrame, bundle: TrustV2Bundle) -> pd.DataFrame:
    out = feat_df.copy()
    X = out[bundle.feature_cols].to_numpy(dtype=float)
    pred = bundle.predict_labels(X)
    scores = bundle.decision_scores(X)
    out["v2_pred"] = pred
    out["v2_score_raw"] = scores
    out["v2_status"] = np.where(pred == 1, "reliable", "suspect")
    return out


def agreement_rate(feat_df: pd.DataFrame) -> float:
    if "v1_status" not in feat_df or "v2_status" not in feat_df or feat_df.empty:
        return 0.0
    return float((feat_df["v1_status"] == feat_df["v2_status"]).mean())


def synthetic_checks(
    bundle: TrustV2Bundle,
    baseline_values: np.ndarray,
    timestamps,
    *,
    spike_delta: float | None = None,
) -> dict:
    """Vérifie stuck / spike sur une fenêtre de référence."""
    baseline_values = np.asarray(baseline_values, dtype=float)
    if spike_delta is None:
        spike_delta = float(
            SENSOR_TYPE_CONFIG.get(bundle.sensor_type, {}).get("spike_delta", 20.0)
        )

    stuck = np.full_like(baseline_values, float(np.mean(baseline_values)))
    spike = baseline_values.copy()
    # Pic brutal sur les 3 derniers points (noise-like)
    spike[-3:] = float(baseline_values[-1] + spike_delta)

    results = {}
    for name, vals in (("normal", baseline_values), ("stuck", stuck), ("spike", spike)):
        feat = window_features(vals, timestamps)
        X = pd.DataFrame([feat])[bundle.feature_cols].to_numpy()
        pred = int(bundle.predict_labels(X)[0])
        results[name] = {
            "v2_pred": pred,
            "v2_status": "reliable" if pred == 1 else "suspect",
            "decision": float(bundle.decision_scores(X)[0]),
        }
    results["ok"] = (
        results["normal"]["v2_pred"] == 1
        and results["stuck"]["v2_pred"] == -1
        and results["spike"]["v2_pred"] == -1
    )
    return results


def save_bundle(bundle: TrustV2Bundle, model_path: Path = DEFAULT_MODEL_PATH, meta: dict | None = None):
    model_path = Path(model_path)
    model_path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "scaler": bundle.scaler,
            "model": bundle.model,
            "feature_cols": bundle.feature_cols,
            "sensor_type": bundle.sensor_type,
            "method": bundle.method,
        },
        model_path,
        compress=3,
    )
    meta_path = model_path.with_name(model_path.stem.replace("iforest", "meta") + ".json")
    if meta_path.name == model_path.name:
        meta_path = DEFAULT_META_PATH
    payload = {
        "method": bundle.method,
        "feature_cols": bundle.feature_cols,
        "sensor_type": bundle.sensor_type,
        "model_path": str(model_path),
    }
    if meta:
        payload.update(meta)
    meta_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return model_path, meta_path


def load_bundle(model_path: Path = DEFAULT_MODEL_PATH) -> TrustV2Bundle:
    data = joblib.load(model_path)
    return TrustV2Bundle(
        scaler=data["scaler"],
        model=data["model"],
        feature_cols=list(data["feature_cols"]),
        sensor_type=data.get("sensor_type", "temperature"),
        method=data.get("method", "isolation_forest_v2"),
    )


def score_window_v2(values, timestamps, bundle: TrustV2Bundle) -> dict:
    feat = window_features(np.asarray(values, dtype=float), timestamps)
    X = pd.DataFrame([feat])[bundle.feature_cols].to_numpy()
    pred = int(bundle.predict_labels(X)[0])
    decision = float(bundle.decision_scores(X)[0])
    status = "reliable" if pred == 1 else "suspect"
    return {
        "status": status,
        "score_raw": decision,
        "pred": pred,
        "features": feat,
        "method": bundle.method,
    }
