"""Reconstruction de mesures manquantes — phase D (réf. + KNN + arbres).

Logique pure (sans Django). Les valeurs reconstruites sont toujours marquées
(is_imputed) et ne doivent jamais être confondues avec une mesure réelle.

Méthodes :
  - linear_time     : interpolation linéaire dans le temps (réf.)
  - moving_average  : moyenne mobile puis comblement (réf.)
  - knn             : k plus proches voisins temporels (historique)
  - knn_features    : KNNImputer sklearn sur features (lags + heure + peers)
  - extra_trees     : agrégation d'arbres (historique + peers) — 1.3
"""
from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path
from typing import Sequence

import joblib
import numpy as np
import pandas as pd
from sklearn.ensemble import ExtraTreesRegressor
from sklearn.impute import KNNImputer

METHOD_LINEAR = "linear_time"
METHOD_MOVING_AVERAGE = "moving_average"
METHOD_KNN = "knn"
METHOD_KNN_FEATURES = "knn_features"
METHOD_TREES = "extra_trees"
KNOWN_METHODS = (
    METHOD_LINEAR,
    METHOD_MOVING_AVERAGE,
    METHOD_KNN,
    METHOD_KNN_FEATURES,
    METHOD_TREES,
)
REFERENCE_METHODS = (METHOD_LINEAR, METHOD_MOVING_AVERAGE)

DEFAULT_ARTIFACT_DIR = Path(__file__).resolve().parent / "artifacts"
DEFAULT_TREE_MODEL_PATH = DEFAULT_ARTIFACT_DIR / "impute_extra_trees.joblib"
DEFAULT_TREE_META_PATH = DEFAULT_ARTIFACT_DIR / "impute_extra_trees_meta.json"


@dataclass(frozen=True)
class ImputationResult:
    """Série reconstruite + masque d'imputation."""

    timestamps: pd.DatetimeIndex
    values: np.ndarray  # float, sans NaN si possible
    is_imputed: np.ndarray  # True = valeur reconstruite (pas une mesure réelle)
    method: str
    n_missing_before: int
    n_imputed: int
    n_still_missing: int

    def to_frame(self) -> pd.DataFrame:
        return pd.DataFrame(
            {
                "timestamp": self.timestamps,
                "value": self.values,
                "is_imputed": self.is_imputed,
            }
        )


def _to_series(
    timestamps: Sequence | pd.DatetimeIndex | None,
    values: Sequence | np.ndarray | pd.Series,
) -> pd.Series:
    """Construit une Series indexée par temps (ou RangeIndex si pas de timestamps)."""
    arr = np.asarray(values, dtype=float)
    if timestamps is None:
        return pd.Series(arr, dtype=float)

    ts = pd.to_datetime(list(timestamps), utc=True, errors="coerce")
    s = pd.Series(arr, index=pd.DatetimeIndex(ts), dtype=float)
    # index invalides : on garde l'ordre d'origine via RangeIndex
    if s.index.hasnans:
        return pd.Series(arr, dtype=float)
    # en cas de doublons d'horodatage, garde la première occurrence
    if not s.index.is_unique:
        s = s[~s.index.duplicated(keep="first")]
    return s.sort_index()


def _mask_from_original_and_filled(
    original: np.ndarray, filled: np.ndarray
) -> tuple[np.ndarray, int, int]:
    """is_imputed = était manquant ET maintenant non manquant."""
    was_missing = np.isnan(original)
    still_missing = np.isnan(filled)
    is_imputed = was_missing & ~still_missing
    return (
        is_imputed,
        int(was_missing.sum()),
        int(still_missing.sum()),
    )


def impute_linear(
    values: Sequence | np.ndarray | pd.Series,
    timestamps: Sequence | pd.DatetimeIndex | None = None,
) -> ImputationResult:
    """
    Interpolation temporelle linéaire des trous (NaN).

    - Avec timestamps : interpolate(method='time')
    - Sans timestamps : interpolate(method='linear') sur l'ordre des points
    - Trous en tête / fin : limit_direction='both' (extrapolation linéaire locale)
    """
    s = _to_series(timestamps, values)
    original = s.to_numpy(dtype=float, copy=True)

    if timestamps is not None and isinstance(s.index, pd.DatetimeIndex) and not s.index.hasnans:
        filled_s = s.interpolate(method="time", limit_direction="both")
        method = METHOD_LINEAR
    else:
        filled_s = s.interpolate(method="linear", limit_direction="both")
        method = METHOD_LINEAR

    filled = filled_s.to_numpy(dtype=float)
    is_imputed, n_miss, n_still = _mask_from_original_and_filled(original, filled)
    idx = (
        s.index
        if isinstance(s.index, pd.DatetimeIndex)
        else pd.DatetimeIndex([pd.NaT] * len(filled))
    )

    return ImputationResult(
        timestamps=idx,
        values=filled,
        is_imputed=is_imputed,
        method=method,
        n_missing_before=n_miss,
        n_imputed=int(is_imputed.sum()),
        n_still_missing=n_still,
    )


def impute_moving_average(
    values: Sequence | np.ndarray | pd.Series,
    timestamps: Sequence | pd.DatetimeIndex | None = None,
    *,
    window: int = 5,
    min_periods: int = 1,
) -> ImputationResult:
    """
    Moyenne mobile centrée pour estimer les trous.

    1. Calcule rolling mean sur les points **observés** (les NaN ne votent pas).
    2. Remplit les positions manquantes avec la moyenne locale.
    3. Reliquat (trous aux extrémités) : fallback interpolate linear order.
    """
    if window < 1:
        raise ValueError("window doit être >= 1")

    s = _to_series(timestamps, values)
    original = s.to_numpy(dtype=float, copy=True)

    # moyenne mobile uniquement sur valeurs connues
    roll = s.rolling(window=window, min_periods=min_periods, center=True).mean()
    filled_s = s.copy()
    missing = s.isna()
    filled_s = filled_s.where(~missing, roll)

    # combler ce qui reste (extrémités / fenêtres vides)
    if filled_s.isna().any():
        if isinstance(s.index, pd.DatetimeIndex) and s.index.is_monotonic_increasing:
            filled_s = filled_s.interpolate(method="time", limit_direction="both")
        else:
            filled_s = filled_s.interpolate(method="linear", limit_direction="both")
        # dernier recours : ffill/bfill
        filled_s = filled_s.ffill().bfill()

    filled = filled_s.to_numpy(dtype=float)
    is_imputed, n_miss, n_still = _mask_from_original_and_filled(original, filled)

    if isinstance(s.index, pd.DatetimeIndex):
        idx = s.index
    else:
        idx = pd.DatetimeIndex([pd.NaT] * len(filled))

    return ImputationResult(
        timestamps=idx,
        values=filled,
        is_imputed=is_imputed,
        method=METHOD_MOVING_AVERAGE,
        n_missing_before=n_miss,
        n_imputed=int(is_imputed.sum()),
        n_still_missing=n_still,
    )


def _time_coords(
    n: int, timestamps: Sequence | pd.DatetimeIndex | None
) -> np.ndarray:
    """Coordonnées temporelles numériques (secondes UTC ou index)."""
    if timestamps is None:
        return np.arange(n, dtype=float)
    ts = pd.to_datetime(list(timestamps), utc=True, errors="coerce")
    idx = pd.DatetimeIndex(ts)
    if len(idx) != n or idx.isna().any():
        return np.arange(n, dtype=float)
    return idx.asi8.astype(float) / 1e9


def impute_knn(
    values: Sequence | np.ndarray | pd.Series,
    timestamps: Sequence | pd.DatetimeIndex | None = None,
    *,
    n_neighbors: int = 5,
) -> ImputationResult:
    """
    KNN temporel (voisins / historique).

    Pour chaque point manquant, moyenne pondérée (1/distance) des k mesures
    observées les plus proches dans le temps (passé et futur).
    """
    s = _to_series(timestamps, values)
    original = s.to_numpy(dtype=float, copy=True)
    n = len(original)
    filled = original.copy()
    observed = np.flatnonzero(~np.isnan(original))
    missing = np.flatnonzero(np.isnan(original))

    if len(observed) == 0:
        return ImputationResult(
            timestamps=s.index if isinstance(s.index, pd.DatetimeIndex)
            else pd.DatetimeIndex([pd.NaT] * n),
            values=filled,
            is_imputed=np.zeros(n, dtype=bool),
            method=METHOD_KNN,
            n_missing_before=int(np.isnan(original).sum()),
            n_imputed=0,
            n_still_missing=int(np.isnan(filled).sum()),
        )

    t = _time_coords(n, timestamps if timestamps is not None else (
        s.index if isinstance(s.index, pd.DatetimeIndex) else None
    ))
    k = max(1, min(int(n_neighbors), len(observed)))

    for i in missing:
        dist = np.abs(t[observed] - t[i])
        order = np.argsort(dist)[:k]
        neigh = observed[order]
        d = np.maximum(dist[order], 1e-9)
        w = 1.0 / d
        filled[i] = float(np.average(original[neigh], weights=w))

    is_imputed, n_miss, n_still = _mask_from_original_and_filled(original, filled)
    idx = (
        s.index
        if isinstance(s.index, pd.DatetimeIndex)
        else pd.DatetimeIndex([pd.NaT] * n)
    )
    return ImputationResult(
        timestamps=idx,
        values=filled,
        is_imputed=is_imputed,
        method=METHOD_KNN,
        n_missing_before=n_miss,
        n_imputed=int(is_imputed.sum()),
        n_still_missing=n_still,
    )


def _feature_matrix_for_knn(
    values: np.ndarray,
    timestamps: Sequence | pd.DatetimeIndex | None,
    peer_matrix: np.ndarray | None,
    n_lags: int,
) -> np.ndarray:
    """
    Matrice (n, features) pour KNNImputer :
    valeur cible + lags + leads + heure cyclique (+ peers optionnels).
    """
    n = len(values)
    cols = [values.astype(float).copy()]
    for lag in range(1, n_lags + 1):
        lag_col = np.full(n, np.nan)
        lag_col[lag:] = values[:-lag]
        cols.append(lag_col)
        lead_col = np.full(n, np.nan)
        lead_col[:-lag] = values[lag:]
        cols.append(lead_col)

    # heure (si timestamps)
    hour = np.zeros(n)
    if timestamps is not None:
        ts = pd.to_datetime(list(timestamps), utc=True, errors="coerce")
        if not (hasattr(ts, "isna") and ts.isna().all()):
            hours = pd.DatetimeIndex(ts).hour.astype(float)
            hours = np.nan_to_num(hours, nan=0.0)
            hour = hours
    cols.append(np.sin(2 * np.pi * hour / 24.0))
    cols.append(np.cos(2 * np.pi * hour / 24.0))

    if peer_matrix is not None:
        peers = np.asarray(peer_matrix, dtype=float)
        if peers.ndim == 1:
            peers = peers.reshape(-1, 1)
        if peers.shape[0] != n:
            raise ValueError("peer_matrix doit avoir autant de lignes que values")
        for j in range(peers.shape[1]):
            cols.append(peers[:, j])

    return np.column_stack(cols)


def impute_knn_features(
    values: Sequence | np.ndarray | pd.Series,
    timestamps: Sequence | pd.DatetimeIndex | None = None,
    *,
    n_neighbors: int = 5,
    n_lags: int = 3,
    peer_matrix: np.ndarray | None = None,
) -> ImputationResult:
    """
    KNNImputer sklearn sur features (historique/lags + heure + capteurs voisins).

    La colonne 0 est la série cible ; le masque is_imputed ne marque que
    les trous de cette série. Si des NaN restent, fallback sur KNN temporel.
    """
    s = _to_series(timestamps, values)
    original = s.to_numpy(dtype=float, copy=True)
    n = len(original)
    X = _feature_matrix_for_knn(original, timestamps, peer_matrix, n_lags)

    # StandardScaler ignore les NaN via masque partiel : impute d'abord sur X scalé
    # KNNImputer gère les NaN nativement → pas de scale des colonnes manquantes ok
    k = max(1, min(int(n_neighbors), max(1, int((~np.isnan(original)).sum()))))
    imputer = KNNImputer(n_neighbors=k, weights="distance")
    X_filled = imputer.fit_transform(X)
    filled = X_filled[:, 0].astype(float)

    # repli si encore des NaN sur la cible
    if np.isnan(filled).any():
        knn_fb = impute_knn(original, timestamps, n_neighbors=n_neighbors)
        still = np.isnan(filled)
        filled[still] = knn_fb.values[still]

    is_imputed, n_miss, n_still = _mask_from_original_and_filled(original, filled)
    idx = (
        s.index
        if isinstance(s.index, pd.DatetimeIndex)
        else pd.DatetimeIndex([pd.NaT] * n)
    )
    return ImputationResult(
        timestamps=idx,
        values=filled,
        is_imputed=is_imputed,
        method=METHOD_KNN_FEATURES,
        n_missing_before=n_miss,
        n_imputed=int(is_imputed.sum()),
        n_still_missing=n_still,
    )


def _exogenous_features(
    soft_values: np.ndarray,
    timestamps: Sequence | pd.DatetimeIndex | None,
    peer_matrix: np.ndarray | None,
    n_lags: int,
) -> tuple[np.ndarray, list[str]]:
    """Features arbres : lags/leads + heure + peers (sans la cible brute)."""
    n = len(soft_values)
    cols: list[np.ndarray] = []
    names: list[str] = []
    for lag in range(1, n_lags + 1):
        lag_col = np.full(n, np.nan)
        lag_col[lag:] = soft_values[:-lag]
        lead_col = np.full(n, np.nan)
        lead_col[:-lag] = soft_values[lag:]
        cols.extend([lag_col, lead_col])
        names.extend([f"lag_{lag}", f"lead_{lag}"])

    hour = np.zeros(n)
    if timestamps is not None:
        ts = pd.to_datetime(list(timestamps), utc=True, errors="coerce")
        idx = pd.DatetimeIndex(ts)
        if len(idx) == n and not idx.isna().any():
            hour = idx.hour.astype(float)
    cols.append(np.sin(2 * np.pi * hour / 24.0))
    cols.append(np.cos(2 * np.pi * hour / 24.0))
    names.extend(["hour_sin", "hour_cos"])

    if peer_matrix is not None:
        peers = np.asarray(peer_matrix, dtype=float)
        if peers.ndim == 1:
            peers = peers.reshape(-1, 1)
        if peers.shape[0] != n:
            raise ValueError("peer_matrix doit avoir autant de lignes que values")
        for j in range(peers.shape[1]):
            p = peers[:, j].copy()
            if np.isnan(p).any():
                p = (
                    pd.Series(p)
                    .interpolate(limit_direction="both")
                    .ffill()
                    .bfill()
                    .to_numpy(dtype=float)
                )
            cols.append(p)
            names.append(f"peer_{j}")

    X_df = pd.DataFrame(np.column_stack(cols), columns=names)
    X_df = X_df.interpolate(limit_direction="both").ffill().bfill()
    return X_df.to_numpy(dtype=float), names


@dataclass
class TreeImputerBundle:
    model: ExtraTreesRegressor
    n_lags: int
    feature_names: list[str]
    method: str = METHOD_TREES

    def predict(self, X: np.ndarray) -> np.ndarray:
        return self.model.predict(X)


def train_tree_imputer(
    values: Sequence | np.ndarray,
    timestamps: Sequence | pd.DatetimeIndex | None = None,
    *,
    peer_matrix: np.ndarray | None = None,
    n_lags: int = 3,
    n_estimators: int = 100,
    max_depth: int | None = 12,
    random_state: int = 42,
) -> TreeImputerBundle:
    """ExtraTrees sur points observés : y=valeur, X=historique + peers."""
    y = np.asarray(values, dtype=float)
    soft = impute_linear(y, timestamps).values
    X, names = _exogenous_features(soft, timestamps, peer_matrix, n_lags)
    train_mask = ~np.isnan(y)
    n_train = int(train_mask.sum())
    if n_train < 5:
        raise ValueError("Pas assez de points observés pour entraîner ExtraTrees")

    model = ExtraTreesRegressor(
        n_estimators=n_estimators,
        max_depth=max_depth,
        random_state=random_state,
        n_jobs=-1,
        min_samples_leaf=2,
    )
    model.fit(X[train_mask], y[train_mask])
    return TreeImputerBundle(model=model, n_lags=n_lags, feature_names=names)


def impute_trees(
    values: Sequence | np.ndarray | pd.Series,
    timestamps: Sequence | pd.DatetimeIndex | None = None,
    *,
    peer_matrix: np.ndarray | None = None,
    n_lags: int = 3,
    n_estimators: int = 100,
    max_depth: int | None = 12,
    random_state: int = 42,
    bundle: TreeImputerBundle | None = None,
) -> ImputationResult:
    """Imputation ExtraTrees (cahier §7.5). Repli linéaire si échec."""
    s = _to_series(timestamps, values)
    original = s.to_numpy(dtype=float, copy=True)
    n = len(original)
    filled = original.copy()
    missing = np.isnan(original)
    idx = (
        s.index
        if isinstance(s.index, pd.DatetimeIndex)
        else pd.DatetimeIndex([pd.NaT] * n)
    )

    if not missing.any():
        return ImputationResult(
            timestamps=idx,
            values=filled,
            is_imputed=np.zeros(n, dtype=bool),
            method=METHOD_TREES,
            n_missing_before=0,
            n_imputed=0,
            n_still_missing=0,
        )

    if bundle is None:
        try:
            bundle = train_tree_imputer(
                original,
                timestamps,
                peer_matrix=peer_matrix,
                n_lags=n_lags,
                n_estimators=n_estimators,
                max_depth=max_depth,
                random_state=random_state,
            )
        except ValueError:
            lin = impute_linear(original, timestamps)
            return ImputationResult(
                timestamps=lin.timestamps,
                values=lin.values,
                is_imputed=lin.is_imputed,
                method=METHOD_TREES,
                n_missing_before=lin.n_missing_before,
                n_imputed=lin.n_imputed,
                n_still_missing=lin.n_still_missing,
            )

    soft = impute_linear(original, timestamps).values
    X, _ = _exogenous_features(soft, timestamps, peer_matrix, bundle.n_lags)
    filled[missing] = bundle.predict(X[missing])

    if np.isnan(filled).any():
        lin = impute_linear(filled, timestamps)
        still = np.isnan(filled)
        filled[still] = lin.values[still]

    is_imputed, n_miss, n_still = _mask_from_original_and_filled(original, filled)
    return ImputationResult(
        timestamps=idx,
        values=filled,
        is_imputed=is_imputed,
        method=METHOD_TREES,
        n_missing_before=n_miss,
        n_imputed=int(is_imputed.sum()),
        n_still_missing=n_still,
    )


def save_tree_imputer(
    bundle: TreeImputerBundle,
    path: Path = DEFAULT_TREE_MODEL_PATH,
    meta: dict | None = None,
) -> tuple[Path, Path]:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    joblib.dump(
        {
            "model": bundle.model,
            "n_lags": bundle.n_lags,
            "feature_names": bundle.feature_names,
            "method": bundle.method,
        },
        path,
        compress=3,
    )
    meta_path = path.with_name(path.stem + "_meta.json")
    payload = {
        "method": bundle.method,
        "n_lags": bundle.n_lags,
        "feature_names": bundle.feature_names,
        "n_estimators": getattr(bundle.model, "n_estimators", None),
        "model_path": str(path),
    }
    if meta:
        payload.update(meta)
    meta_path.write_text(json.dumps(payload, indent=2, default=str), encoding="utf-8")
    return path, meta_path


def load_tree_imputer(path: Path = DEFAULT_TREE_MODEL_PATH) -> TreeImputerBundle:
    data = joblib.load(path)
    return TreeImputerBundle(
        model=data["model"],
        n_lags=int(data["n_lags"]),
        feature_names=list(data["feature_names"]),
        method=data.get("method", METHOD_TREES),
    )


def impute(
    values: Sequence | np.ndarray | pd.Series,
    timestamps: Sequence | pd.DatetimeIndex | None = None,
    *,
    method: str = METHOD_LINEAR,
    window: int = 5,
    n_neighbors: int = 5,
    n_lags: int = 3,
    peer_matrix: np.ndarray | None = None,
    n_estimators: int = 100,
    bundle: TreeImputerBundle | None = None,
) -> ImputationResult:
    """Dispatch des méthodes de reconstruction."""
    if method == METHOD_LINEAR:
        return impute_linear(values, timestamps)
    if method == METHOD_MOVING_AVERAGE:
        return impute_moving_average(values, timestamps, window=window)
    if method == METHOD_KNN:
        return impute_knn(values, timestamps, n_neighbors=n_neighbors)
    if method == METHOD_KNN_FEATURES:
        return impute_knn_features(
            values,
            timestamps,
            n_neighbors=n_neighbors,
            n_lags=n_lags,
            peer_matrix=peer_matrix,
        )
    if method == METHOD_TREES:
        return impute_trees(
            values,
            timestamps,
            peer_matrix=peer_matrix,
            n_lags=n_lags,
            n_estimators=n_estimators,
            bundle=bundle,
        )
    raise ValueError(f"Méthode inconnue: {method!r}. Connues: {KNOWN_METHODS}")


def mask_random_gaps(
    values: Sequence | np.ndarray,
    *,
    fraction: float = 0.1,
    rng: np.random.Generator | None = None,
    seed: int = 42,
) -> tuple[np.ndarray, np.ndarray]:
    """
    Masque aléatoire pour évaluation (jeu de test masqué).

    Retourne (values_with_nan, hole_mask) où hole_mask marque les points
    volontairement cachés (parmi les valeurs initialement valides).
    """
    arr = np.asarray(values, dtype=float).copy()
    valid = np.flatnonzero(~np.isnan(arr))
    if len(valid) == 0:
        return arr, np.zeros(len(arr), dtype=bool)

    rng = rng or np.random.default_rng(seed)
    n_holes = max(1, int(round(fraction * len(valid))))
    n_holes = min(n_holes, len(valid))
    chosen = rng.choice(valid, size=n_holes, replace=False)
    hole_mask = np.zeros(len(arr), dtype=bool)
    hole_mask[chosen] = True
    arr[hole_mask] = np.nan
    return arr, hole_mask


def mae_on_holes(
    y_true: Sequence | np.ndarray,
    y_pred: Sequence | np.ndarray,
    hole_mask: np.ndarray,
) -> float:
    """MAE uniquement sur les points masqués (évaluation reconstruction)."""
    true = np.asarray(y_true, dtype=float)
    pred = np.asarray(y_pred, dtype=float)
    m = np.asarray(hole_mask, dtype=bool) & ~np.isnan(true) & ~np.isnan(pred)
    if not m.any():
        return float("nan")
    return float(np.mean(np.abs(true[m] - pred[m])))


def evaluate_on_masked(
    values: Sequence | np.ndarray,
    timestamps: Sequence | pd.DatetimeIndex | None = None,
    *,
    fraction: float = 0.1,
    window: int = 5,
    n_neighbors: int = 5,
    n_lags: int = 3,
    n_estimators: int = 80,
    peer_matrix: np.ndarray | None = None,
    seed: int = 42,
    methods: Sequence[str] | None = None,
) -> pd.DataFrame:
    """
    Évaluation sur jeu masqué : tire des trous, reconstruit, MAE sur trous.

    Tableau comparatif des méthodes (références + KNN + arbres).
    """
    true = np.asarray(values, dtype=float)
    masked, holes = mask_random_gaps(true, fraction=fraction, seed=seed)
    methods = list(methods) if methods is not None else list(KNOWN_METHODS)

    peer_masked = None
    if peer_matrix is not None:
        peer_masked = np.asarray(peer_matrix, dtype=float).copy()
        if peer_masked.ndim == 1:
            peer_masked = peer_masked.reshape(-1, 1)

    def _family(m: str) -> str:
        if m in REFERENCE_METHODS:
            return "reference"
        if m in (METHOD_KNN, METHOD_KNN_FEATURES):
            return "knn"
        if m == METHOD_TREES:
            return "trees"
        return "other"

    rows = []
    for method in methods:
        kwargs: dict = {}
        if method == METHOD_MOVING_AVERAGE:
            kwargs["window"] = window
        if method in (METHOD_KNN, METHOD_KNN_FEATURES):
            kwargs["n_neighbors"] = n_neighbors
        if method in (METHOD_KNN_FEATURES, METHOD_TREES):
            kwargs["n_lags"] = n_lags
            kwargs["peer_matrix"] = peer_masked
        if method == METHOD_TREES:
            kwargs["n_estimators"] = n_estimators
        res = impute(masked, timestamps, method=method, **kwargs)
        mae = mae_on_holes(true, res.values, holes)
        rows.append(
            {
                "method": method,
                "mae": mae,
                "n_holes": int(holes.sum()),
                "n_imputed": res.n_imputed,
                "n_still_missing": res.n_still_missing,
                "family": _family(method),
            }
        )
    out = pd.DataFrame(rows).sort_values("mae").reset_index(drop=True)
    out["rank"] = np.arange(1, len(out) + 1)
    return out


def compare_reference_methods(
    values: Sequence | np.ndarray,
    timestamps: Sequence | pd.DatetimeIndex | None = None,
    *,
    fraction: float = 0.1,
    window: int = 5,
    seed: int = 42,
) -> pd.DataFrame:
    """Compare linear_time et moving_average (aliases 1.1)."""
    return evaluate_on_masked(
        values,
        timestamps,
        fraction=fraction,
        window=window,
        seed=seed,
        methods=REFERENCE_METHODS,
    )


def compare_imputation_methods(
    values: Sequence | np.ndarray,
    timestamps: Sequence | pd.DatetimeIndex | None = None,
    *,
    fraction: float = 0.1,
    window: int = 5,
    n_neighbors: int = 5,
    n_lags: int = 3,
    n_estimators: int = 80,
    peer_matrix: np.ndarray | None = None,
    seed: int = 42,
) -> pd.DataFrame:
    """Tableau MAE : références + KNN + extra_trees (1.1–1.3)."""
    return evaluate_on_masked(
        values,
        timestamps,
        fraction=fraction,
        window=window,
        n_neighbors=n_neighbors,
        n_lags=n_lags,
        n_estimators=n_estimators,
        peer_matrix=peer_matrix,
        seed=seed,
        methods=KNOWN_METHODS,
    )


def run_self_checks() -> None:
    """Asserts rapides (références + KNN + arbres). Exécutable sans Django."""
    vals = np.array([10.0, 12.0, np.nan, np.nan, 18.0], dtype=float)
    ts = pd.date_range("2024-01-01", periods=5, freq="h", tz="UTC")
    lin = impute_linear(vals, ts)
    assert lin.n_imputed == 2
    assert not np.isnan(lin.values).any()
    assert 12.0 < lin.values[2] < 18.0

    ma = impute_moving_average(vals, ts, window=3)
    assert ma.n_imputed == 2

    knn = impute_knn(vals, ts, n_neighbors=2)
    assert knn.n_imputed == 2
    assert not np.isnan(knn.values).any()

    knn_f = impute_knn_features(vals, ts, n_neighbors=2, n_lags=1)
    assert knn_f.n_imputed == 2

    # arbres : série plus longue pour l'entraînement
    rng = np.random.default_rng(0)
    n = 120
    t_long = pd.date_range("2024-01-01", periods=n, freq="h", tz="UTC")
    true_long = 20 + np.sin(np.linspace(0, 8 * np.pi, n)) + 0.05 * rng.normal(size=n)
    missing_long = true_long.copy()
    missing_long[20:25] = np.nan
    missing_long[70:73] = np.nan
    trees = impute_trees(missing_long, t_long, n_lags=3, n_estimators=40)
    assert trees.n_imputed == 8
    assert not trees.is_imputed[0]
    assert not np.isnan(trees.values).any()

    bundle = train_tree_imputer(true_long, t_long, n_lags=2, n_estimators=30)
    path, meta_path = save_tree_imputer(bundle, meta={"test": True})
    loaded = load_tree_imputer(path)
    assert loaded.n_lags == 2
    assert path.exists() and meta_path.exists()

    true = np.linspace(20, 25, 50)
    masked, holes = mask_random_gaps(true, fraction=0.15, seed=0)
    filled = impute_linear(masked, None)
    assert mae_on_holes(true, filled.values, holes) < 1.0

    df_ref = compare_reference_methods(true, fraction=0.1, seed=1)
    assert set(df_ref["method"]) == set(REFERENCE_METHODS)

    df_all = compare_imputation_methods(true_long, t_long, fraction=0.1, seed=1, n_estimators=40)
    assert METHOD_TREES in set(df_all["method"])
    assert METHOD_KNN in set(df_all["method"])
    assert df_all["mae"].notna().all()

    print("imputation self-checks OK (1.1 + 1.2 + 1.3)")
    print(f"tree model: {path} ({path.stat().st_size // 1024} KB)")


if __name__ == "__main__":
    run_self_checks()
