"""Small NumPy neural-network trainer shared by the coordinator and the worker.

Keep this file identical in services/api/app/workloads/ml_core.py and
services/worker-agent/ml_core.py. The coordinator uses it to prepare data, evaluate
returned models on a held-out set lenders never see, and check that each lender's
reported training loss is real.

Models: hidden = 0 is linear (logistic / linear regression); hidden > 0 adds one
ReLU hidden layer. Classification uses softmax cross-entropy, regression uses
mean squared error on a standardised target.
"""

from __future__ import annotations

import csv
import io
import json
import math
from pathlib import Path
from typing import Any, Optional

import numpy as np

MAX_ROWS = 200_000
MAX_FEATURES = 500


# ------------------------------------------------------------------ data
def load_table(path: Path, target: str, task: str) -> dict[str, Any]:
    """Read a CSV with a header row. Returns features, raw target and metadata."""
    raw = path.read_bytes()
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.reader(io.StringIO(text))
    try:
        header = [h.strip() for h in next(reader)]
    except StopIteration:
        raise ValueError("The CSV file is empty.")
    if len(header) < 2:
        raise ValueError("The CSV needs at least one feature column and a target column.")
    target = target.strip() or header[-1]
    if target not in header:
        raise ValueError(f"Column '{target}' not found. Columns: {', '.join(header[:20])}")
    t_idx = header.index(target)
    feats = [i for i in range(len(header)) if i != t_idx]
    if len(feats) > MAX_FEATURES:
        raise ValueError(f"At most {MAX_FEATURES} feature columns.")
    rows_x: list[list[float]] = []
    rows_y: list[str] = []
    for line_no, row in enumerate(reader, start=2):
        if not row or all(not c.strip() for c in row):
            continue
        if len(row) != len(header):
            raise ValueError(f"Row {line_no} has {len(row)} values, expected {len(header)}.")
        try:
            rows_x.append([float(row[i]) for i in feats])
        except ValueError:
            raise ValueError(f"Row {line_no}: feature columns must be numeric.")
        rows_y.append(row[t_idx].strip())
        if len(rows_x) > MAX_ROWS:
            raise ValueError(f"At most {MAX_ROWS:,} rows.")
    if len(rows_x) < 20:
        raise ValueError("At least 20 data rows are needed.")
    x = np.asarray(rows_x, dtype=np.float64)
    if not np.isfinite(x).all():
        raise ValueError("Feature columns contain missing or infinite values.")

    if task == "auto":
        try:
            numeric = np.asarray([float(v) for v in rows_y])
            distinct = np.unique(numeric)
            task = "classification" if len(distinct) <= 20 and np.all(distinct == np.round(distinct)) else "regression"
        except ValueError:
            task = "classification"
    meta: dict[str, Any] = {"task": task, "features": [header[i] for i in feats], "target": target}
    if task == "classification":
        classes = sorted(set(rows_y), key=lambda v: (_num_or_inf(v), v))
        if len(classes) < 2:
            raise ValueError("The target column needs at least two classes.")
        if len(classes) > 100:
            raise ValueError("At most 100 classes.")
        index = {c: i for i, c in enumerate(classes)}
        y = np.asarray([index[v] for v in rows_y], dtype=np.int64)
        meta.update(classes=classes, n_out=len(classes))
    else:
        try:
            y = np.asarray([float(v) for v in rows_y], dtype=np.float64)
        except ValueError:
            raise ValueError("Regression needs a numeric target column.")
        meta.update(n_out=1)
    return {"x": x, "y": y, "meta": meta}


def _num_or_inf(v: str) -> float:
    try:
        return float(v)
    except ValueError:
        return math.inf


def split_and_scale(table: dict[str, Any], validation_split: float, seed: int) -> tuple[dict, dict, dict]:
    """Shuffle, split into train/validation, standardise with training statistics."""
    x, y, meta = table["x"], table["y"], dict(table["meta"])
    rng = np.random.default_rng(seed)
    order = rng.permutation(len(x))
    n_val = max(1, int(round(len(x) * validation_split)))
    val_idx, train_idx = order[:n_val], order[n_val:]
    mean = x[train_idx].mean(axis=0)
    std = x[train_idx].std(axis=0)
    std[std == 0] = 1.0
    xs = (x - mean) / std
    ys = y.astype(np.float64) if meta["task"] == "regression" else y
    if meta["task"] == "regression":
        y_mean, y_std = float(ys[train_idx].mean()), float(ys[train_idx].std() or 1.0)
        ys = (ys - y_mean) / y_std
        meta.update(y_mean=y_mean, y_std=y_std)
    meta.update(x_mean=mean.tolist(), x_std=std.tolist(), n_in=x.shape[1])
    train = {"x": xs[train_idx].astype(np.float32), "y": ys[train_idx]}
    val = {"x": xs[val_idx].astype(np.float32), "y": ys[val_idx]}
    return train, val, meta


def save_dataset(path: Path, data: dict, meta: dict) -> None:
    with open(path, "wb") as fh:
        np.savez_compressed(fh, x=data["x"], y=data["y"], meta=np.frombuffer(json.dumps(meta).encode(), dtype=np.uint8))


def load_dataset(path: Path) -> tuple[dict, dict]:
    with np.load(path, allow_pickle=False) as z:
        meta = json.loads(bytes(z["meta"]).decode())
        return {"x": z["x"].astype(np.float32), "y": z["y"]}, meta


# ------------------------------------------------------------------ model
PARAM_NAMES = ("w1", "b1", "w2", "b2")


def init_params(n_in: int, hidden: int, n_out: int, seed: int) -> dict[str, np.ndarray]:
    rng = np.random.default_rng(seed)
    if hidden <= 0:
        return {"w1": np.zeros((n_in, n_out), np.float32), "b1": np.zeros(n_out, np.float32)}
    return {
        "w1": (rng.standard_normal((n_in, hidden)) * math.sqrt(2.0 / n_in)).astype(np.float32),
        "b1": np.zeros(hidden, np.float32),
        "w2": (rng.standard_normal((hidden, n_out)) * math.sqrt(1.0 / hidden)).astype(np.float32),
        "b2": np.zeros(n_out, np.float32),
    }


def _forward(params: dict[str, np.ndarray], x: np.ndarray) -> tuple[np.ndarray, Optional[np.ndarray]]:
    if "w2" not in params:
        return x @ params["w1"] + params["b1"], None
    h = np.maximum(0.0, x @ params["w1"] + params["b1"])
    return h @ params["w2"] + params["b2"], h


def loss_and_grads(params: dict[str, np.ndarray], x: np.ndarray, y: np.ndarray, task: str, l2: float = 1e-4) -> tuple[float, dict[str, np.ndarray]]:
    out, h = _forward(params, x)
    n = len(x)
    if task == "classification":
        z = out - out.max(axis=1, keepdims=True)
        p = np.exp(z)
        p /= p.sum(axis=1, keepdims=True)
        loss = float(-np.log(p[np.arange(n), y] + 1e-12).mean())
        d = p
        d[np.arange(n), y] -= 1.0
        d /= n
    else:
        err = out[:, 0] - y
        loss = float((err ** 2).mean())
        d = (2.0 / n) * err[:, None]
    grads: dict[str, np.ndarray] = {}
    if h is None:
        grads["w1"] = x.T @ d + l2 * params["w1"]
        grads["b1"] = d.sum(axis=0)
    else:
        grads["w2"] = h.T @ d + l2 * params["w2"]
        grads["b2"] = d.sum(axis=0)
        dh = (d @ params["w2"].T) * (h > 0)
        grads["w1"] = x.T @ dh + l2 * params["w1"]
        grads["b1"] = dh.sum(axis=0)
    return loss, grads


def train(
    params: dict[str, np.ndarray],
    data: dict,
    task: str,
    *,
    lr: float,
    batch_size: int,
    seed: int,
    epochs: Optional[int] = None,
    steps: Optional[int] = None,
    momentum: float = 0.9,
    history_points: int = 100,
) -> tuple[dict[str, np.ndarray], list[float]]:
    """Minibatch SGD with momentum, for a number of epochs or of steps."""
    x, y = data["x"], data["y"]
    n = len(x)
    bs = max(1, min(batch_size, n))
    per_epoch = math.ceil(n / bs)
    total = steps if steps is not None else (epochs or 1) * per_epoch
    rng = np.random.default_rng(seed)
    vel = {k: np.zeros_like(v) for k, v in params.items()}
    every = max(1, total // history_points)
    history: list[float] = []
    order = rng.permutation(n)
    pos = 0
    running = 0.0
    for step in range(total):
        if pos + bs > n:
            order = rng.permutation(n)
            pos = 0
        idx = order[pos:pos + bs]
        pos += bs
        loss, grads = loss_and_grads(params, x[idx], y[idx], task)
        if not math.isfinite(loss):
            raise ValueError("Training diverged (loss is not finite). Try a lower learning rate.")
        running = loss if step == 0 else 0.95 * running + 0.05 * loss
        for k in params:
            vel[k] = momentum * vel[k] - lr * grads[k].astype(np.float32)
            params[k] = params[k] + vel[k]
        if (step + 1) % every == 0 or step == total - 1:
            history.append(round(running, 6))
    return params, history[-history_points:]


def evaluate(params: dict[str, np.ndarray], data: dict, meta: dict) -> dict[str, float]:
    out, _ = _forward(params, data["x"])
    y = data["y"]
    if meta["task"] == "classification":
        z = out - out.max(axis=1, keepdims=True)
        p = np.exp(z)
        p /= p.sum(axis=1, keepdims=True)
        loss = float(-np.log(p[np.arange(len(y)), y] + 1e-12).mean())
        acc = float((out.argmax(axis=1) == y).mean())
        return {"loss": round(loss, 6), "accuracy": round(acc, 6)}
    err = out[:, 0] - y
    mse = float((err ** 2).mean())
    rmse = math.sqrt(mse) * float(meta.get("y_std", 1.0))
    return {"loss": round(mse, 6), "rmse": round(rmse, 6)}


def save_params(path: Path, params: dict[str, np.ndarray], meta: Optional[dict] = None) -> None:
    arrays = {k: v for k, v in params.items()}
    if meta is not None:
        arrays["meta"] = np.frombuffer(json.dumps(meta).encode(), dtype=np.uint8)
    with open(path, "wb") as fh:
        np.savez_compressed(fh, **arrays)


def load_params(path: Path) -> dict[str, np.ndarray]:
    with np.load(path, allow_pickle=False) as z:
        params = {k: z[k].astype(np.float32) for k in z.files if k in PARAM_NAMES}
    if not params or not all(np.isfinite(v).all() for v in params.values()):
        raise ValueError("Model weights are missing or not finite.")
    return params


def same_shapes(a: dict[str, np.ndarray], b: dict[str, np.ndarray]) -> bool:
    return a.keys() == b.keys() and all(a[k].shape == b[k].shape for k in a)


def flatten(params: dict[str, np.ndarray]) -> np.ndarray:
    return np.concatenate([params[k].ravel() for k in PARAM_NAMES if k in params])


def unflatten(vec: np.ndarray, like: dict[str, np.ndarray]) -> dict[str, np.ndarray]:
    out, pos = {}, 0
    for k in PARAM_NAMES:
        if k in like:
            size = like[k].size
            out[k] = vec[pos:pos + size].reshape(like[k].shape).astype(np.float32)
            pos += size
    return out
