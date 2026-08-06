"""
Axe 3 — Modèle profond séquentiel multi-tâches (GRU, PyTorch).

Entrée : fenêtre de 2 h de mesures multi-capteurs (température, humidité, CO₂,
présence, durée d'absence, dépassement de seuil, heure encodée en sinus/cosinus)
échantillonnées toutes les 5 min.

Trois têtes partagent le même encodeur récurrent :
  - `waste` : probabilité qu'un épisode de gaspillage survienne dans les 2 h ;
  - `temp`  : température attendue à l'horizon ;
  - `occ`   : taux d'occupation moyen attendu sur l'horizon.

Le partage de représentation est l'intérêt du multi-tâches : prévoir la
température et l'occupation contraint l'encodeur à modéliser la dynamique
thermique, ce que la seule étiquette binaire de gaspillage (rare) ne suffit
pas à imposer.

Artefacts : energy_waste_gru.pt + energy_waste_gru_meta.json
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
import pandas as pd

from .energy_waste import (
    DEFAULT_MODEL_DIR,
    HORIZON_STEPS,
    SEQ_CHANNELS,
    STEP_MINUTES,
    WINDOW_STEPS,
    SplitIndices,
    best_threshold,
    evaluate_predictions,
    group_time_split,
    sequence_from_arrays,
)

DEFAULT_DL_PATH = DEFAULT_MODEL_DIR / "energy_waste_gru.pt"
DEFAULT_DL_META_PATH = DEFAULT_MODEL_DIR / "energy_waste_gru_meta.json"

HIDDEN_SIZE = 64
NUM_LAYERS = 2
DROPOUT = 0.15
LEARNING_RATE = 2e-3
BATCH_SIZE = 256
PATIENCE = 8
# La PR-AUC de validation est bruitée d'une époque à l'autre : sans plancher,
# l'arrêt précoce peut retenir un état quasi non entraîné.
MIN_EPOCHS = 15
# Pondération des tâches : la classification porte l'objectif produit, les
# régressions jouent le rôle de régularisateurs.
LOSS_WEIGHTS = {"waste": 1.0, "temp": 0.35, "occ": 0.25}


def _torch():
    """Import différé : PyTorch n'est pas requis pour servir les baselines."""
    import torch

    return torch


def build_model(n_channels: int, hidden_size: int = HIDDEN_SIZE,
                num_layers: int = NUM_LAYERS, dropout: float = DROPOUT):
    torch = _torch()
    nn = torch.nn

    class MultiTaskGRU(nn.Module):
        """Encodeur GRU partagé + trois têtes de prédiction."""

        def __init__(self):
            super().__init__()
            self.gru = nn.GRU(
                input_size=n_channels,
                hidden_size=hidden_size,
                num_layers=num_layers,
                batch_first=True,
                dropout=dropout if num_layers > 1 else 0.0,
            )
            self.norm = nn.LayerNorm(hidden_size)
            self.shared = nn.Sequential(
                nn.Linear(hidden_size, hidden_size),
                nn.ReLU(),
                nn.Dropout(dropout),
            )
            self.head_waste = nn.Linear(hidden_size, 1)
            self.head_temp = nn.Linear(hidden_size, 1)
            self.head_occ = nn.Linear(hidden_size, 1)

        def forward(self, x):
            out, _ = self.gru(x)
            h = self.shared(self.norm(out[:, -1, :]))
            return (
                self.head_waste(h).squeeze(-1),
                self.head_temp(h).squeeze(-1),
                self.head_occ(h).squeeze(-1),
            )

    return MultiTaskGRU()


@dataclass
class SequenceScaler:
    """Standardisation par canal, ajustée sur l'entraînement uniquement."""

    mean: np.ndarray
    std: np.ndarray

    @classmethod
    def fit(cls, seq: np.ndarray) -> "SequenceScaler":
        flat = seq.reshape(-1, seq.shape[-1])
        mean = flat.mean(axis=0)
        std = flat.std(axis=0)
        std[std < 1e-6] = 1.0
        return cls(mean=mean.astype(np.float32), std=std.astype(np.float32))

    def transform(self, seq: np.ndarray) -> np.ndarray:
        return ((np.asarray(seq, dtype=np.float32) - self.mean) / self.std).astype(np.float32)


@dataclass
class GRUBundle:
    """Artefact servi en production, interface identique au bundle Random Forest."""

    model: Any  # torch.nn.Module (import différé)
    scaler: SequenceScaler
    channels: list
    temp_mean: float
    temp_std: float
    threshold: float = 0.5
    window_steps: int = WINDOW_STEPS
    horizon_steps: int = HORIZON_STEPS
    step_minutes: int = STEP_MINUTES
    temp_threshold: float = 26.0
    method: str = "gru_multitask_v1"

    @property
    def horizon_minutes(self) -> int:
        return self.horizon_steps * self.step_minutes

    def predict_sequence(self, seq: np.ndarray) -> dict:
        torch = _torch()
        x = torch.from_numpy(self.scaler.transform(seq))
        self.model.eval()
        with torch.no_grad():
            logit, temp_z, occ = self.model(x)
        proba = float(torch.sigmoid(logit)[0].item())
        temp_pred = float(temp_z[0].item()) * self.temp_std + self.temp_mean
        occ_pred = float(np.clip(occ[0].item(), 0.0, 1.0))
        thr = float(self.threshold or 0.5)
        return {
            "waste_proba": round(proba, 4),
            "waste_risk": int(proba >= thr),
            "temp_pred": round(temp_pred, 2),
            "occ_pred": round(occ_pred, 3),
            "horizon_minutes": self.horizon_minutes,
            "method": self.method,
            "threshold": round(thr, 3),
        }

    def predict_window(self, temp, hum, co2, motion, timestamp) -> dict:
        """Reconstruit la fenêtre séquentielle puis prédit (API unifiée)."""
        timestamps = timestamp
        if not isinstance(timestamp, (list, tuple, np.ndarray, pd.DatetimeIndex)):
            # Une seule date fournie : on reconstitue la grille régulière amont.
            end = pd.Timestamp(timestamp)
            timestamps = [
                end - pd.Timedelta(minutes=self.step_minutes * (len(temp) - 1 - k))
                for k in range(len(temp))
            ]
        seq = sequence_from_arrays(
            temp, hum, co2, motion, timestamps, temp_thr=self.temp_threshold
        )
        return self.predict_sequence(seq)


def _batches(n: int, batch_size: int, shuffle: bool, rng):
    idx = np.arange(n)
    if shuffle:
        rng.shuffle(idx)
    for start in range(0, n, batch_size):
        yield idx[start : start + batch_size]


def train_gru_bundle(
    frame: pd.DataFrame,
    seq: np.ndarray,
    split: SplitIndices | None = None,
    epochs: int = 40,
    hidden_size: int = HIDDEN_SIZE,
    num_layers: int = NUM_LAYERS,
    learning_rate: float = LEARNING_RATE,
    batch_size: int = BATCH_SIZE,
    patience: int = PATIENCE,
    min_epochs: int = MIN_EPOCHS,
    loss_weights: dict | None = None,
    save: bool = True,
    verbose: bool = False,
) -> tuple[GRUBundle, dict]:
    """
    Entraîne le GRU multi-tâches et retourne (bundle, métriques de test).

    Sélection du meilleur état et réglage du seuil de décision sur la
    validation ; évaluation finale sur le segment de test jamais vu.
    """
    torch = _torch()
    nn = torch.nn
    torch.manual_seed(42)
    rng = np.random.default_rng(42)

    weights = dict(LOSS_WEIGHTS)
    weights.update(loss_weights or {})

    split = split or group_time_split(frame)
    if not len(split.val) or not len(split.test):
        raise RuntimeError("Découpage insuffisant pour entraîner le modèle séquentiel")

    y_w = frame["y_waste"].to_numpy(dtype=np.float32)
    y_t = frame["y_temp"].to_numpy(dtype=np.float32)
    y_o = frame["y_occ"].to_numpy(dtype=np.float32)

    scaler = SequenceScaler.fit(seq[split.train])
    temp_mean = float(y_t[split.train].mean())
    temp_std = float(y_t[split.train].std() or 1.0)

    def tensors(idx):
        return (
            torch.from_numpy(scaler.transform(seq[idx])),
            torch.from_numpy(y_w[idx]),
            torch.from_numpy((y_t[idx] - temp_mean) / temp_std),
            torch.from_numpy(y_o[idx]),
        )

    Xtr, wtr, ttr, otr = tensors(split.train)
    Xva, wva, tva, ova = tensors(split.val)
    Xte, _, _, _ = tensors(split.test)

    model = build_model(seq.shape[-1], hidden_size=hidden_size, num_layers=num_layers)
    # Rééquilibrage : les épisodes de gaspillage sont minoritaires.
    pos = float(y_w[split.train].sum())
    neg = float(len(split.train) - pos)
    pos_weight = torch.tensor([max(1.0, neg / max(pos, 1.0))], dtype=torch.float32)
    bce = nn.BCEWithLogitsLoss(pos_weight=pos_weight)
    huber = nn.SmoothL1Loss()
    optimizer = torch.optim.AdamW(model.parameters(), lr=learning_rate, weight_decay=1e-4)
    scheduler = torch.optim.lr_scheduler.ReduceLROnPlateau(
        optimizer, mode="max", factor=0.5, patience=3
    )

    from sklearn.metrics import average_precision_score

    # Critère de sélection d'époque : PR-AUC restreinte aux instants où la pièce
    # n'est pas encore en gaspillage. La PR-AUC globale sature (les
    # continuations d'épisode, triviales, dominent l'échantillon) et ne
    # distingue plus les époques ; la version « débuts » suit l'objectif produit.
    val_onset = frame["waste_now"].to_numpy(dtype=int)[split.val] == 0
    y_val = y_w[split.val]
    onset_usable = bool(val_onset.any()) and len(np.unique(y_val[val_onset])) > 1

    def selection_score(proba_val):
        if onset_usable:
            return float(average_precision_score(y_val[val_onset], proba_val[val_onset]))
        if len(np.unique(y_val)) > 1:
            return float(average_precision_score(y_val, proba_val))
        return None

    best_score, best_state, best_epoch, stale = -1.0, None, -1, 0
    history = []

    for epoch in range(epochs):
        model.train()
        total = 0.0
        for batch in _batches(len(split.train), batch_size, True, rng):
            optimizer.zero_grad()
            logit, temp_z, occ = model(Xtr[batch])
            loss = (
                weights["waste"] * bce(logit, wtr[batch])
                + weights["temp"] * huber(temp_z, ttr[batch])
                + weights["occ"] * huber(occ, otr[batch])
            )
            loss.backward()
            nn.utils.clip_grad_norm_(model.parameters(), 5.0)
            optimizer.step()
            total += float(loss.item()) * len(batch)

        model.eval()
        with torch.no_grad():
            logit_va, temp_va, occ_va = model(Xva)
            val_loss = float(
                weights["waste"] * bce(logit_va, wva)
                + weights["temp"] * huber(temp_va, tva)
                + weights["occ"] * huber(occ_va, ova)
            )
            proba_va = torch.sigmoid(logit_va).numpy()

        score = selection_score(proba_va)
        if score is None:
            score = -val_loss
        scheduler.step(score)
        history.append(
            {
                "epoch": epoch + 1,
                "train_loss": round(total / max(1, len(split.train)), 5),
                "val_loss": round(val_loss, 5),
                "val_onset_pr_auc": round(score, 5),
            }
        )
        if verbose:
            print(history[-1])

        if score > best_score + 1e-5:
            best_score, best_epoch, stale = score, epoch + 1, 0
            best_state = {k: v.detach().clone() for k, v in model.state_dict().items()}
        else:
            stale += 1
            if stale >= patience and (epoch + 1) >= min_epochs:
                break

    if best_state is not None:
        model.load_state_dict(best_state)

    model.eval()
    with torch.no_grad():
        proba_va = torch.sigmoid(model(Xva)[0]).numpy()
        logit_te, temp_te, occ_te = model(Xte)
        proba_te = torch.sigmoid(logit_te).numpy()
        temp_pred = temp_te.numpy() * temp_std + temp_mean
        occ_pred = np.clip(occ_te.numpy(), 0.0, 1.0)

    threshold, _ = best_threshold(y_w[split.val], proba_va)

    bundle = GRUBundle(
        model=model,
        scaler=scaler,
        channels=list(SEQ_CHANNELS),
        temp_mean=temp_mean,
        temp_std=temp_std,
        threshold=threshold,
    )

    metrics = evaluate_predictions(
        frame, split.test, proba_te, threshold, temp_pred=temp_pred, occ_pred=occ_pred
    )
    metrics.update(split.sizes())
    metrics["model"] = bundle.method
    metrics["best_epoch"] = best_epoch
    metrics["epochs_run"] = len(history)
    metrics["val_onset_pr_auc"] = round(float(best_score), 5)
    metrics["params"] = int(sum(p.numel() for p in model.parameters()))
    metrics["hidden_size"] = hidden_size
    metrics["num_layers"] = num_layers
    metrics["loss_weights"] = weights

    if save:
        save_gru_bundle(bundle)
        save_meta = {
            "method": bundle.method,
            "channels": bundle.channels,
            "hidden_size": hidden_size,
            "num_layers": num_layers,
            "window_steps": WINDOW_STEPS,
            "horizon_steps": HORIZON_STEPS,
            "step_minutes": STEP_MINUTES,
            "threshold": threshold,
            "metrics": metrics,
            "history": history,
        }
        DEFAULT_DL_META_PATH.write_text(
            json.dumps(save_meta, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    return bundle, metrics


def save_gru_bundle(bundle: GRUBundle, path: Path = DEFAULT_DL_PATH) -> Path:
    """Sauvegarde poids + normalisation + configuration (pas l'objet Python)."""
    torch = _torch()
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    torch.save(
        {
            "state_dict": bundle.model.state_dict(),
            "n_channels": len(bundle.channels),
            "channels": bundle.channels,
            "hidden_size": bundle.model.gru.hidden_size,
            "num_layers": bundle.model.gru.num_layers,
            "scaler_mean": bundle.scaler.mean,
            "scaler_std": bundle.scaler.std,
            "temp_mean": bundle.temp_mean,
            "temp_std": bundle.temp_std,
            "threshold": bundle.threshold,
            "window_steps": bundle.window_steps,
            "horizon_steps": bundle.horizon_steps,
            "step_minutes": bundle.step_minutes,
            "temp_threshold": bundle.temp_threshold,
            "method": bundle.method,
        },
        path,
    )
    return path


def load_gru_bundle(path: Path = DEFAULT_DL_PATH) -> GRUBundle:
    torch = _torch()
    payload = torch.load(Path(path), map_location="cpu", weights_only=False)
    model = build_model(
        payload["n_channels"],
        hidden_size=payload["hidden_size"],
        num_layers=payload["num_layers"],
    )
    model.load_state_dict(payload["state_dict"])
    model.eval()
    return GRUBundle(
        model=model,
        scaler=SequenceScaler(
            mean=np.asarray(payload["scaler_mean"], dtype=np.float32),
            std=np.asarray(payload["scaler_std"], dtype=np.float32),
        ),
        channels=list(payload["channels"]),
        temp_mean=float(payload["temp_mean"]),
        temp_std=float(payload["temp_std"]),
        threshold=float(payload["threshold"]),
        window_steps=int(payload["window_steps"]),
        horizon_steps=int(payload["horizon_steps"]),
        step_minutes=int(payload["step_minutes"]),
        temp_threshold=float(payload["temp_threshold"]),
        method=str(payload["method"]),
    )
