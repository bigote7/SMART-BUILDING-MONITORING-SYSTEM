"""
Axe 3 — Anticipation du gaspillage énergétique (phase H).

Chaîne complète : construction du jeu de données (fenêtres séquentielles
multi-capteurs), baselines de référence, modèle multi-tâches et sélection du
champion.

Cible : prédire à l'horizon H (≈ 2 h) l'apparition d'un épisode de gaspillage
(pièce vide ≥ NO_MOTION_THRESHOLD et T > TEMP_ENERGY_THRESHOLD), ainsi que la
température et l'occupation à H — soit trois tâches apprises conjointement.

Modèles comparés :
  - `persistence`          : l'état courant persiste à l'horizon ;
  - `logistic_regression`  : baseline linéaire sur descripteurs agrégés ;
  - `random_forest`        : baseline non linéaire sur descripteurs agrégés ;
  - `rf_multitask`         : Random Forest multi-tâches (waste + T + occ) ;
  - `gru_multitask`        : GRU séquentiel multi-tâches (voir energy_waste_dl).

Artefacts : ml_engine/artifacts/energy_waste_*.
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import RandomForestClassifier, RandomForestRegressor
from sklearn.linear_model import LinearRegression, LogisticRegression
from sklearn.metrics import (
    accuracy_score,
    average_precision_score,
    f1_score,
    mean_absolute_error,
    precision_score,
    recall_score,
    roc_auc_score,
)
from sklearn.preprocessing import StandardScaler

from ai_engine.rules import NO_MOTION_THRESHOLD, TEMP_ENERGY_THRESHOLD

from .energy_sim import ROOM_ARCHETYPES, energy_series_to_dataframe, generate_energy_room

DEFAULT_MODEL_DIR = Path(__file__).resolve().parent / "artifacts"
DEFAULT_MODEL_PATH = DEFAULT_MODEL_DIR / "energy_waste_multitask.joblib"
DEFAULT_META_PATH = DEFAULT_MODEL_DIR / "energy_waste_meta.json"

STEP_MINUTES = 5
WINDOW_STEPS = 24  # 2 h de passé observé
HORIZON_STEPS = 24  # 2 h d'anticipation
EMPTY_STEPS_NEEDED = max(1, int(np.ceil(NO_MOTION_THRESHOLD / (STEP_MINUTES * 60))))
HORIZON_MINUTES = HORIZON_STEPS * STEP_MINUTES

# Canaux fournis pas à pas au modèle séquentiel.
SEQ_CHANNELS = [
    "temperature",
    "humidity",
    "co2",
    "motion",
    "empty_streak",
    "temp_above_thr",
    "hour_sin",
    "hour_cos",
]

# Descripteurs agrégés utilisés par les baselines et le RF multi-tâches.
FEATURE_NAMES = [
    "temp_last",
    "temp_mean",
    "temp_std",
    "temp_slope",
    "temp_max",
    "hum_last",
    "hum_mean",
    "co2_last",
    "co2_mean",
    "motion_last",
    "motion_mean",
    "empty_streak",
    "waste_now",
    "hour_sin",
    "hour_cos",
    "weekday",
    "temp_above_thr",
]

REQUIRED_COLUMNS = ("timestamp", "temperature", "humidity", "co2", "motion")


# ---------------------------------------------------------------------------
# Étiquetage
# ---------------------------------------------------------------------------
def _empty_streak(motion: np.ndarray) -> np.ndarray:
    """Nombre de pas consécutifs sans présence détectée."""
    streak = np.zeros(len(motion), dtype=int)
    for i, m in enumerate(motion):
        if m < 0.5:
            streak[i] = (streak[i - 1] + 1) if i else 1
        else:
            streak[i] = 0
    return streak


def waste_mask(
    temp: np.ndarray,
    motion: np.ndarray,
    temp_thr: float = TEMP_ENERGY_THRESHOLD,
    empty_needed: int = EMPTY_STEPS_NEEDED,
) -> np.ndarray:
    """Règle métier appliquée pas à pas : pièce vide assez longtemps et T > seuil."""
    streak = _empty_streak(motion)
    return (streak >= empty_needed) & (temp > temp_thr)


def episode_onsets(waste_now: np.ndarray) -> np.ndarray:
    """Indices de début d'épisode de gaspillage (transitions 0 → 1)."""
    w = np.asarray(waste_now, dtype=int)
    if len(w) == 0:
        return np.array([], dtype=int)
    onsets = [0] if w[0] == 1 else []
    onsets.extend(np.flatnonzero((w[1:] == 1) & (w[:-1] == 0)) + 1)
    return np.asarray(onsets, dtype=int)


def build_dataset(
    df: pd.DataFrame,
    window: int = WINDOW_STEPS,
    horizon: int = HORIZON_STEPS,
    temp_thr: float = TEMP_ENERGY_THRESHOLD,
    group: Any = 0,
) -> tuple[pd.DataFrame, np.ndarray]:
    """
    Construit descripteurs agrégés + tenseur séquentiel alignés ligne à ligne.

    Retourne `(frame, seq)` où `frame` contient les descripteurs, les cibles
    (`y_waste`, `y_temp`, `y_occ`), `waste_now` et `steps_to_waste`, et où
    `seq` a la forme (n_lignes, window, len(SEQ_CHANNELS)).
    """
    missing = [c for c in REQUIRED_COLUMNS if c not in df.columns]
    if missing:
        raise ValueError(f"Colonnes manquantes pour l'axe 3 : {missing}")

    df = df.sort_values("timestamp").reset_index(drop=True)
    temp = df["temperature"].to_numpy(dtype=float)
    hum = df["humidity"].to_numpy(dtype=float)
    co2 = df["co2"].to_numpy(dtype=float)
    motion = df["motion"].to_numpy(dtype=float)
    ts = pd.to_datetime(df["timestamp"])

    n_total = len(df)
    if n_total < window + horizon + 1:
        return pd.DataFrame(), np.empty((0, window, len(SEQ_CHANNELS)), dtype=np.float32)

    streak = _empty_streak(motion)
    waste_now = waste_mask(temp, motion, temp_thr=temp_thr).astype(int)

    hours = np.array([t.hour + t.minute / 60.0 for t in ts], dtype=float)
    hour_sin = np.sin(2 * np.pi * hours / 24.0)
    hour_cos = np.cos(2 * np.pi * hours / 24.0)
    above = (temp > temp_thr).astype(float)
    # Saturation de la série d'absence pour rester dans une échelle bornée.
    streak_scaled = np.minimum(streak, 4 * horizon) / float(4 * horizon)

    channels = np.column_stack(
        [temp, hum, co2, motion, streak_scaled, above, hour_sin, hour_cos]
    ).astype(np.float32)

    idx = np.arange(window - 1, n_total - horizon)
    rows = []
    seq = np.empty((len(idx), window, len(SEQ_CHANNELS)), dtype=np.float32)

    for pos, i in enumerate(idx):
        w0 = i - window + 1
        seq[pos] = channels[w0 : i + 1]

        tw = temp[w0 : i + 1]
        hw = hum[w0 : i + 1]
        cw = co2[w0 : i + 1]
        mw = motion[w0 : i + 1]

        future = waste_now[i + 1 : i + 1 + horizon]
        first = int(np.argmax(future)) + 1 if future.any() else -1

        rows.append(
            {
                "temp_last": float(tw[-1]),
                "temp_mean": float(np.mean(tw)),
                "temp_std": float(np.std(tw)),
                "temp_slope": float(tw[-1] - tw[0]) / max(1, window - 1),
                "temp_max": float(np.max(tw)),
                "hum_last": float(hw[-1]),
                "hum_mean": float(np.mean(hw)),
                "co2_last": float(cw[-1]),
                "co2_mean": float(np.mean(cw)),
                "motion_last": float(mw[-1]),
                "motion_mean": float(np.mean(mw)),
                "empty_streak": int(streak[i]),
                "waste_now": int(waste_now[i]),
                "hour_sin": float(hour_sin[i]),
                "hour_cos": float(hour_cos[i]),
                "weekday": int(ts.iloc[i].weekday()),
                "temp_above_thr": int(above[i]),
                "y_waste": int(future.any()),
                "y_temp": float(temp[i + horizon]),
                "y_occ": float(np.mean(motion[i + 1 : i + 1 + horizon])),
                "steps_to_waste": first,
                "timestamp": ts.iloc[i],
                "group": group,
            }
        )

    return pd.DataFrame(rows), seq


def build_labeled_frame(
    df: pd.DataFrame,
    window: int = WINDOW_STEPS,
    horizon: int = HORIZON_STEPS,
    temp_thr: float = TEMP_ENERGY_THRESHOLD,
) -> pd.DataFrame:
    """Descripteurs agrégés uniquement (compatibilité notebooks)."""
    frame, _ = build_dataset(df, window=window, horizon=horizon, temp_thr=temp_thr)
    return frame


def features_matrix(frame: pd.DataFrame) -> np.ndarray:
    return frame[FEATURE_NAMES].to_numpy(dtype=float)


# ---------------------------------------------------------------------------
# Découpage temporel purgé, par pièce
# ---------------------------------------------------------------------------
@dataclass
class SplitIndices:
    train: np.ndarray
    val: np.ndarray
    test: np.ndarray

    def sizes(self) -> dict:
        return {
            "n_train": int(len(self.train)),
            "n_val": int(len(self.val)),
            "n_test": int(len(self.test)),
        }


def group_time_split(
    frame: pd.DataFrame,
    val_ratio: float = 0.15,
    test_ratio: float = 0.20,
    purge: int = HORIZON_STEPS,
) -> SplitIndices:
    """
    Découpage chronologique *à l'intérieur de chaque pièce*, avec purge.

    Les `purge` lignes situées à la frontière de deux segments sont retirées :
    leur étiquette regarde vers l'avenir et chevaucherait le segment suivant
    (fuite d'information classique en séries temporelles).
    """
    train, val, test = [], [], []
    positions = np.arange(len(frame))
    groups = frame["group"].to_numpy() if "group" in frame.columns else np.zeros(len(frame))

    timestamps = frame["timestamp"].to_numpy()
    for g in pd.unique(groups):
        pos_g = positions[groups == g]
        pos_g = pos_g[np.argsort(timestamps[pos_g], kind="stable")]
        n = len(pos_g)
        n_test = int(n * test_ratio)
        n_val = int(n * val_ratio)
        n_train = n - n_val - n_test
        if n_train <= purge or n_val <= 0 or n_test <= 0:
            train.append(pos_g)
            continue
        train.append(pos_g[: max(0, n_train - purge)])
        val.append(pos_g[n_train : max(n_train, n_train + n_val - purge)])
        test.append(pos_g[n_train + n_val :])

    def _cat(chunks):
        return (
            np.concatenate(chunks).astype(int)
            if chunks
            else np.array([], dtype=int)
        )

    return SplitIndices(train=_cat(train), val=_cat(val), test=_cat(test))


# ---------------------------------------------------------------------------
# Métriques
# ---------------------------------------------------------------------------
def classification_metrics(y_true, y_pred, y_proba=None) -> dict:
    out = {
        "accuracy": round(float(accuracy_score(y_true, y_pred)), 4),
        "precision": round(float(precision_score(y_true, y_pred, zero_division=0)), 4),
        "recall": round(float(recall_score(y_true, y_pred, zero_division=0)), 4),
        "f1": round(float(f1_score(y_true, y_pred, zero_division=0)), 4),
        "auc": None,
        "pr_auc": None,
    }
    if y_proba is not None and len(np.unique(y_true)) > 1:
        try:
            out["auc"] = round(float(roc_auc_score(y_true, y_proba)), 4)
            out["pr_auc"] = round(float(average_precision_score(y_true, y_proba)), 4)
        except ValueError:
            pass
    return out


def best_threshold(y_true, y_proba, grid=None) -> tuple[float, float]:
    """Seuil maximisant le F1 (réglé sur validation, jamais sur test)."""
    y_true = np.asarray(y_true, dtype=int)
    y_proba = np.asarray(y_proba, dtype=float)
    if len(np.unique(y_true)) < 2:
        return 0.5, 0.0
    grid = grid if grid is not None else np.linspace(0.05, 0.95, 91)
    scores = [f1_score(y_true, (y_proba >= t).astype(int), zero_division=0) for t in grid]
    k = int(np.argmax(scores))
    return round(float(grid[k]), 3), round(float(scores[k]), 4)


def anticipation_lead_minutes(
    waste_now: np.ndarray,
    y_proba: np.ndarray,
    threshold: float = 0.5,
    step_minutes: int = STEP_MINUTES,
    horizon_steps: int = HORIZON_STEPS,
    groups: np.ndarray | None = None,
) -> dict:
    """
    Délai d'anticipation réel, mesuré contre les épisodes *observés*.

    Pour chaque début d'épisode de gaspillage à l'instant j, on remonte le
    temps tant que l'alarme du modèle est active ; le délai est la durée
    pendant laquelle l'alarme précédait l'épisode, plafonnée à l'horizon.

    Attention : la métrique se mesure sur `waste_now` (état réellement
    observé) et non sur l'étiquette `y_waste` déjà décalée dans le futur —
    sinon un modèle bruité qui déclenche en permanence obtiendrait le
    meilleur délai.
    """
    waste_now = np.asarray(waste_now, dtype=int)
    alarm = (np.asarray(y_proba, dtype=float) >= threshold).astype(int)
    if groups is None:
        groups = np.zeros(len(waste_now), dtype=int)
    groups = np.asarray(groups)

    leads: list[float] = []
    anticipated = 0
    total = 0
    max_lead = horizon_steps * step_minutes

    for g in pd.unique(groups):
        mask = groups == g
        w = waste_now[mask]
        a = alarm[mask]
        for j in episode_onsets(w):
            total += 1
            k = j - 1
            steps = 0
            while k >= 0 and a[k] == 1 and w[k] == 0 and steps < horizon_steps:
                steps += 1
                k -= 1
            lead = min(steps * step_minutes, max_lead)
            leads.append(lead)
            if steps > 0:
                anticipated += 1

    if total == 0:
        return {
            "episodes": 0,
            "lead_mean_min": None,
            "lead_median_min": None,
            "anticipated_pct": None,
        }
    return {
        "episodes": int(total),
        "lead_mean_min": round(float(np.mean(leads)), 1),
        "lead_median_min": round(float(np.median(leads)), 1),
        "anticipated_pct": round(100.0 * anticipated / total, 1),
    }


def evaluate_predictions(frame: pd.DataFrame, idx: np.ndarray, proba, threshold: float,
                         temp_pred=None, occ_pred=None) -> dict:
    """Bloc de métriques homogène pour tous les modèles comparés."""
    sub = frame.iloc[idx]
    y_true = sub["y_waste"].to_numpy(dtype=int)
    proba = np.asarray(proba, dtype=float)
    pred = (proba >= threshold).astype(int)

    report = {
        "threshold": round(float(threshold), 3),
        "waste": classification_metrics(y_true, pred, proba),
        "anticipation": anticipation_lead_minutes(
            sub["waste_now"].to_numpy(dtype=int),
            proba,
            threshold=threshold,
            groups=sub["group"].to_numpy(),
        ),
    }

    # Sous-ensemble décisif : la pièce n'est pas encore en gaspillage. C'est là
    # que l'anticipation a de la valeur, et là que la persistance est aveugle
    # par construction (elle ne peut prédire que la continuation).
    fresh = sub["waste_now"].to_numpy(dtype=int) == 0
    if fresh.any() and len(np.unique(y_true[fresh])) > 1:
        report["waste_onset"] = classification_metrics(
            y_true[fresh], pred[fresh], proba[fresh]
        )
        report["waste_onset"]["n"] = int(fresh.sum())
    else:
        report["waste_onset"] = None
    if temp_pred is not None:
        report["temp_mae"] = round(
            float(mean_absolute_error(sub["y_temp"].to_numpy(dtype=float), temp_pred)), 4
        )
    if occ_pred is not None:
        report["occ_mae"] = round(
            float(mean_absolute_error(sub["y_occ"].to_numpy(dtype=float), occ_pred)), 4
        )
    return report


# ---------------------------------------------------------------------------
# Modèle multi-tâches Random Forest
# ---------------------------------------------------------------------------
@dataclass
class EnergyWasteBundle:
    """Artefact servi en production (compatible joblib)."""

    scaler: StandardScaler
    waste_model: Any
    temp_model: Any
    occ_model: Any
    feature_names: list
    window_steps: int = WINDOW_STEPS
    horizon_steps: int = HORIZON_STEPS
    step_minutes: int = STEP_MINUTES
    temp_threshold: float = TEMP_ENERGY_THRESHOLD
    method: str = "rf_multitask_v2"
    threshold: float = 0.5

    @property
    def horizon_minutes(self) -> int:
        return self.horizon_steps * self.step_minutes

    def predict_row(self, feats: np.ndarray) -> dict:
        X = self.scaler.transform(np.asarray(feats, dtype=float).reshape(1, -1))
        proba = float(self.waste_model.predict_proba(X)[0, 1])
        thr = float(getattr(self, "threshold", 0.5) or 0.5)
        return {
            "waste_proba": round(proba, 4),
            "waste_risk": int(proba >= thr),
            "temp_pred": round(float(self.temp_model.predict(X)[0]), 2),
            "occ_pred": round(float(np.clip(self.occ_model.predict(X)[0], 0.0, 1.0)), 3),
            "horizon_minutes": self.horizon_minutes,
            "method": self.method,
            "threshold": round(thr, 3),
        }

    def predict_window(self, temp, hum, co2, motion, timestamp) -> dict:
        """Point d'entrée unifié (même signature que le modèle séquentiel)."""
        feats = extract_features_from_arrays(
            temp, hum, co2, motion, timestamp, temp_thr=self.temp_threshold
        )
        return self.predict_row(feats)


def train_multitask_bundle(
    frame: pd.DataFrame,
    split: SplitIndices | None = None,
    test_ratio: float = 0.20,
) -> tuple[EnergyWasteBundle, dict]:
    """Random Forest multi-tâches : risque de gaspillage + température + occupation."""
    split = split or group_time_split(frame, test_ratio=test_ratio)
    X = features_matrix(frame)
    y_w = frame["y_waste"].to_numpy(dtype=int)
    y_t = frame["y_temp"].to_numpy(dtype=float)
    y_o = frame["y_occ"].to_numpy(dtype=float)

    scaler = StandardScaler().fit(X[split.train])
    Xtr = scaler.transform(X[split.train])
    Xva = scaler.transform(X[split.val]) if len(split.val) else Xtr
    Xte = scaler.transform(X[split.test]) if len(split.test) else Xtr

    waste_model = RandomForestClassifier(
        n_estimators=300,
        max_depth=14,
        min_samples_leaf=2,
        class_weight="balanced_subsample",
        random_state=42,
        n_jobs=-1,
    ).fit(Xtr, y_w[split.train])

    temp_model = RandomForestRegressor(
        n_estimators=300, max_depth=16, min_samples_leaf=2, random_state=42, n_jobs=-1
    ).fit(Xtr, y_t[split.train])

    occ_model = RandomForestRegressor(
        n_estimators=200, max_depth=12, min_samples_leaf=2, random_state=42, n_jobs=-1
    ).fit(Xtr, y_o[split.train])

    if len(split.val):
        thr, _ = best_threshold(y_w[split.val], waste_model.predict_proba(Xva)[:, 1])
    else:
        thr = 0.5

    bundle = EnergyWasteBundle(
        scaler=scaler,
        waste_model=waste_model,
        temp_model=temp_model,
        occ_model=occ_model,
        feature_names=list(FEATURE_NAMES),
        threshold=thr,
    )

    eval_idx = split.test if len(split.test) else split.train
    metrics = evaluate_predictions(
        frame,
        eval_idx,
        waste_model.predict_proba(Xte if len(split.test) else Xtr)[:, 1],
        thr,
        temp_pred=temp_model.predict(Xte if len(split.test) else Xtr),
        occ_pred=occ_model.predict(Xte if len(split.test) else Xtr),
    )
    metrics.update(split.sizes())
    metrics["model"] = bundle.method
    return bundle, metrics


# ---------------------------------------------------------------------------
# Baselines
# ---------------------------------------------------------------------------
def evaluate_baselines(
    frame: pd.DataFrame,
    split: SplitIndices | None = None,
    test_ratio: float = 0.20,
) -> dict:
    """Persistance, régression logistique/linéaire et Random Forest simple."""
    split = split or group_time_split(frame, test_ratio=test_ratio)
    X = features_matrix(frame)
    y_w = frame["y_waste"].to_numpy(dtype=int)
    y_t = frame["y_temp"].to_numpy(dtype=float)

    tr, va, te = split.train, split.val, split.test
    if not len(te):
        te = tr
    va = va if len(va) else tr

    results = {}

    # 1) Persistance : « ce qui est vrai maintenant le restera à l'horizon ».
    persist_proba = frame["waste_now"].to_numpy(dtype=float)
    results["persistence"] = evaluate_predictions(
        frame, te, persist_proba[te], 0.5,
        temp_pred=frame["temp_last"].to_numpy(dtype=float)[te],
    )

    # 2) Régression (logistique pour le risque, linéaire pour la température).
    scaler = StandardScaler().fit(X[tr])
    Xtr, Xva, Xte = scaler.transform(X[tr]), scaler.transform(X[va]), scaler.transform(X[te])
    logit = LogisticRegression(max_iter=1000, class_weight="balanced").fit(Xtr, y_w[tr])
    thr_lr, _ = best_threshold(y_w[va], logit.predict_proba(Xva)[:, 1])
    lin = LinearRegression().fit(Xtr, y_t[tr])
    results["logistic_regression"] = evaluate_predictions(
        frame, te, logit.predict_proba(Xte)[:, 1], thr_lr, temp_pred=lin.predict(Xte)
    )

    # 3) Random Forest mono-tâche (référence non linéaire).
    rf_c = RandomForestClassifier(
        n_estimators=250,
        max_depth=12,
        min_samples_leaf=3,
        class_weight="balanced_subsample",
        random_state=42,
        n_jobs=-1,
    ).fit(X[tr], y_w[tr])
    thr_rf, _ = best_threshold(y_w[va], rf_c.predict_proba(X[va])[:, 1])
    rf_r = RandomForestRegressor(
        n_estimators=250, max_depth=14, min_samples_leaf=3, random_state=42, n_jobs=-1
    ).fit(X[tr], y_t[tr])
    results["random_forest"] = evaluate_predictions(
        frame, te, rf_c.predict_proba(X[te])[:, 1], thr_rf, temp_pred=rf_r.predict(X[te])
    )

    return {
        **split.sizes(),
        "positive_rate_train": round(float(np.mean(y_w[tr])), 4),
        "positive_rate_test": round(float(np.mean(y_w[te])), 4),
        "baselines": results,
    }


# ---------------------------------------------------------------------------
# Sources de données
# ---------------------------------------------------------------------------
def make_training_frame(
    n_hours: int = 24 * 28,
    n_rooms: int = 4,
    seed: int = 42,
    room_types: list[str] | None = None,
) -> tuple[pd.DataFrame, np.ndarray]:
    """Jeu simulé : `n_rooms` pièces d'archétypes variés."""
    room_types = room_types or list(ROOM_ARCHETYPES.keys())
    frames, seqs = [], []
    for r in range(n_rooms):
        room_type = room_types[r % len(room_types)]
        series = generate_energy_room(
            n_hours=n_hours,
            step_minutes=STEP_MINUTES,
            seed=seed + r * 17,
            room_type=room_type,
            faults=False,
        )
        frame, seq = build_dataset(
            energy_series_to_dataframe(series), group=f"sim_{room_type}_{r}"
        )
        if frame.empty:
            continue
        frame["room_type"] = room_type
        frames.append(frame)
        seqs.append(seq)
    if not frames:
        raise RuntimeError("Aucune donnée simulée générée pour l'axe 3")
    return pd.concat(frames, ignore_index=True), np.concatenate(seqs, axis=0)


def make_db_frame(days: int = 30, min_rows: int = 400, building_id=None):
    """
    Jeu construit depuis l'historique réel : une pièce = un groupe.

    Nécessite température + présence ; humidité et CO₂ sont complétés par une
    valeur neutre lorsqu'ils manquent, comme en production.
    """
    from datetime import timedelta

    from django.utils import timezone

    from building.models import Room
    from sensors.models import SensorData

    since = timezone.now() - timedelta(days=days)
    rooms = Room.objects.select_related("floor", "floor__building").prefetch_related("sensors")
    if building_id is not None:
        rooms = rooms.filter(floor__building_id=building_id)

    frames, seqs = [], []
    for room in rooms:
        by_type = {}
        for sensor_type in ("temperature", "humidity", "co2", "motion"):
            sensor = room.sensors.filter(sensor_type=sensor_type).first()
            if not sensor:
                continue
            rows = SensorData.objects.filter(
                sensor=sensor, timestamp__gte=since
            ).order_by("timestamp").values_list("timestamp", "normalized_value")
            rows = list(rows)
            if len(rows) < min_rows:
                continue
            serie = pd.Series(
                [float(v) for _, v in rows],
                index=pd.to_datetime([t for t, _ in rows], utc=True),
            )
            by_type[sensor_type] = serie[~serie.index.duplicated(keep="last")]

        if "temperature" not in by_type or "motion" not in by_type:
            continue

        freq = f"{STEP_MINUTES}min"
        temp = by_type["temperature"].resample(freq).mean().interpolate(limit=6)
        motion = by_type["motion"].resample(freq).max().reindex(temp.index).fillna(0.0)
        hum = (
            by_type["humidity"].resample(freq).mean().reindex(temp.index).interpolate(limit=6)
            if "humidity" in by_type
            else pd.Series(45.0, index=temp.index)
        )
        co2 = (
            by_type["co2"].resample(freq).mean().reindex(temp.index).interpolate(limit=6)
            if "co2" in by_type
            else pd.Series(450.0, index=temp.index)
        )

        df = pd.DataFrame(
            {
                "timestamp": temp.index.tz_localize(None),
                "temperature": temp.to_numpy(),
                "humidity": hum.fillna(45.0).to_numpy(),
                "co2": co2.fillna(450.0).to_numpy(),
                "motion": motion.to_numpy(),
            }
        ).dropna(subset=["temperature"])

        frame, seq = build_dataset(df, group=f"db_room_{room.id}")
        if frame.empty:
            continue
        frame["room_type"] = getattr(room, "type", "") or "unknown"
        frames.append(frame)
        seqs.append(seq)

    if not frames:
        return pd.DataFrame(), np.empty((0, WINDOW_STEPS, len(SEQ_CHANNELS)), dtype=np.float32)
    return pd.concat(frames, ignore_index=True), np.concatenate(seqs, axis=0)


def build_source_dataset(
    source: str = "sim",
    n_hours: int = 24 * 28,
    n_rooms: int = 4,
    seed: int = 42,
    days: int = 30,
    building_id=None,
) -> tuple[pd.DataFrame, np.ndarray, dict]:
    """Assemble le jeu d'entraînement selon la source demandée (sim / db / both)."""
    info = {"source": source, "parts": []}
    frames, seqs = [], []

    if source in ("sim", "both"):
        f, s = make_training_frame(n_hours=n_hours, n_rooms=n_rooms, seed=seed)
        frames.append(f)
        seqs.append(s)
        info["parts"].append({"kind": "sim", "rows": int(len(f)), "rooms": n_rooms})

    if source in ("db", "both"):
        f, s = make_db_frame(days=days, building_id=building_id)
        if len(f):
            frames.append(f)
            seqs.append(s)
            info["parts"].append(
                {"kind": "db", "rows": int(len(f)), "rooms": int(f["group"].nunique())}
            )
        else:
            info["parts"].append({"kind": "db", "rows": 0, "rooms": 0})
            if source == "db":
                raise RuntimeError(
                    "Historique insuffisant en base : lancer seed_realistic_series "
                    "ou utiliser --source sim"
                )

    frame = pd.concat(frames, ignore_index=True)
    seq = np.concatenate(seqs, axis=0)
    info["rows"] = int(len(frame))
    info["groups"] = int(frame["group"].nunique())
    info["positive_rate"] = round(float(frame["y_waste"].mean()), 4)
    return frame, seq, info


# ---------------------------------------------------------------------------
# Persistance des artefacts
# ---------------------------------------------------------------------------
def save_bundle(bundle: EnergyWasteBundle, path: Path = DEFAULT_MODEL_PATH) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, path, compress=3)
    return path


def load_bundle(path: Path = DEFAULT_MODEL_PATH) -> EnergyWasteBundle:
    return joblib.load(path)


def save_meta(meta: dict, path: Path = DEFAULT_META_PATH) -> Path:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")
    return path


def load_meta(path: Path = DEFAULT_META_PATH) -> dict:
    path = Path(path)
    if not path.exists():
        return {}
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (ValueError, OSError):
        return {}


# ---------------------------------------------------------------------------
# Inférence : fenêtre courante → descripteurs
# ---------------------------------------------------------------------------
def extract_features_from_arrays(
    temp: np.ndarray,
    hum: np.ndarray,
    co2: np.ndarray,
    motion: np.ndarray,
    timestamp,
    temp_thr: float = TEMP_ENERGY_THRESHOLD,
) -> np.ndarray:
    """Descripteurs agrégés d'une fenêtre courante (longueur = WINDOW_STEPS)."""
    temp = np.asarray(temp, dtype=float)
    hum = np.asarray(hum, dtype=float)
    co2 = np.asarray(co2, dtype=float)
    motion = np.asarray(motion, dtype=float)
    streak = int(_empty_streak(motion)[-1])
    ts = pd.Timestamp(timestamp)
    hour = ts.hour + ts.minute / 60.0
    return np.asarray(
        [
            float(temp[-1]),
            float(np.mean(temp)),
            float(np.std(temp)),
            float(temp[-1] - temp[0]) / max(1, len(temp) - 1),
            float(np.max(temp)),
            float(hum[-1]),
            float(np.mean(hum)),
            float(co2[-1]),
            float(np.mean(co2)),
            float(motion[-1]),
            float(np.mean(motion)),
            streak,
            int(streak >= EMPTY_STEPS_NEEDED and temp[-1] > temp_thr),
            float(np.sin(2 * np.pi * hour / 24.0)),
            float(np.cos(2 * np.pi * hour / 24.0)),
            int(ts.weekday()),
            int(temp[-1] > temp_thr),
        ],
        dtype=float,
    )


def sequence_from_arrays(
    temp, hum, co2, motion, timestamps, temp_thr: float = TEMP_ENERGY_THRESHOLD
) -> np.ndarray:
    """Tenseur (1, window, C) pour le modèle séquentiel, mêmes canaux qu'à l'entraînement."""
    temp = np.asarray(temp, dtype=float)
    hum = np.asarray(hum, dtype=float)
    co2 = np.asarray(co2, dtype=float)
    motion = np.asarray(motion, dtype=float)
    streak = _empty_streak(motion)
    streak_scaled = np.minimum(streak, 4 * HORIZON_STEPS) / float(4 * HORIZON_STEPS)
    above = (temp > temp_thr).astype(float)
    hours = np.array(
        [pd.Timestamp(t).hour + pd.Timestamp(t).minute / 60.0 for t in timestamps],
        dtype=float,
    )
    channels = np.column_stack(
        [
            temp,
            hum,
            co2,
            motion,
            streak_scaled,
            above,
            np.sin(2 * np.pi * hours / 24.0),
            np.cos(2 * np.pi * hours / 24.0),
        ]
    ).astype(np.float32)
    return channels[np.newaxis, ...]


# ---------------------------------------------------------------------------
# Pipeline complet
# ---------------------------------------------------------------------------
def _champion_score(metrics: dict) -> float:
    """
    Critère de sélection du modèle servi.

    Le F1 global récompense surtout la détection de la continuation d'un
    épisode, que la persistance obtient gratuitement. On pondère donc à parts
    égales le F1 global et le F1 sur les débuts d'épisode, puis on départage
    par le délai d'anticipation.
    """
    f1 = float(metrics.get("waste", {}).get("f1") or 0.0)
    onset = metrics.get("waste_onset") or {}
    f1_onset = float(onset.get("f1") or 0.0)
    lead = metrics.get("anticipation", {}).get("lead_mean_min")
    bonus = (float(lead) / HORIZON_MINUTES) * 0.05 if lead else 0.0
    return 0.5 * f1 + 0.5 * f1_onset + bonus


def run_full_pipeline(
    n_hours: int = 24 * 28,
    n_rooms: int = 4,
    seed: int = 42,
    save: bool = True,
    source: str = "sim",
    days: int = 30,
    building_id=None,
    with_dl: bool = True,
    epochs: int = 40,
) -> dict:
    """
    Entraîne baselines + RF multi-tâches (+ GRU séquentiel), compare et
    désigne le champion servi en production.
    """
    frame, seq, info = build_source_dataset(
        source=source,
        n_hours=n_hours,
        n_rooms=n_rooms,
        seed=seed,
        days=days,
        building_id=building_id,
    )
    split = group_time_split(frame)

    baseline_report = evaluate_baselines(frame, split=split)
    bundle, rf_metrics = train_multitask_bundle(frame, split=split)

    comparison = {
        name: report for name, report in baseline_report["baselines"].items()
    }
    comparison["rf_multitask"] = rf_metrics

    dl_metrics = None
    dl_error = None
    if with_dl:
        try:
            from .energy_waste_dl import train_gru_bundle

            _, dl_metrics = train_gru_bundle(
                frame, seq, split=split, epochs=epochs, save=save
            )
            comparison["gru_multitask"] = dl_metrics
        except Exception as exc:  # torch absent ou entraînement impossible
            dl_error = f"{type(exc).__name__}: {exc}"

    champion = max(comparison.items(), key=lambda kv: _champion_score(kv[1]))[0]

    meta = {
        "method": bundle.method,
        "champion": champion,
        "window_steps": WINDOW_STEPS,
        "horizon_steps": HORIZON_STEPS,
        "step_minutes": STEP_MINUTES,
        "horizon_minutes": HORIZON_MINUTES,
        "temp_threshold": TEMP_ENERGY_THRESHOLD,
        "empty_steps_needed": EMPTY_STEPS_NEEDED,
        "n_samples": int(len(frame)),
        "dataset": info,
        "feature_names": FEATURE_NAMES,
        "seq_channels": SEQ_CHANNELS,
        "split": split.sizes(),
        "positive_rate": baseline_report["positive_rate_test"],
        "baselines": baseline_report,
        "multitask": rf_metrics,
        "deep": dl_metrics,
        "deep_error": dl_error,
        "comparison": comparison,
    }

    if save:
        save_bundle(bundle)
        save_meta(meta)
        meta["artifact"] = str(DEFAULT_MODEL_PATH)

    meta["bundle"] = bundle
    return meta


if __name__ == "__main__":
    report = run_full_pipeline()
    print(json.dumps({k: v for k, v in report.items() if k != "bundle"}, indent=2,
                     ensure_ascii=False, default=str))
