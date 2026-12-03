"""Machine-learning training on the grid.

ml_sweep (hyperparameter sweep)
  Each task trains one complete model with its own settings, for as many epochs as
  requested, on the lender's machine. The coordinator keeps a validation set that
  lenders never see, scores every returned model on it, and checks each lender's
  reported training loss by recomputing it. Models that fail the check are dropped
  and not paid. Result: a leaderboard and the best model.

ml_distributed (collaborative training, low-communication)
  One model is trained across many machines in rounds, the way DiLoCo-style training
  works: each lender trains its own copy on its own shard of the data for many local
  steps, then uploads only the change in weights. The coordinator rejects outlier
  updates, averages the rest, applies an outer Nesterov-momentum step, scores the new
  model on the hidden validation set and starts the next round. Machines can drop
  out between rounds: their task is simply requeued.
"""

import itertools
import json
import math
import shutil
from pathlib import Path
from typing import Any, Optional

import numpy as np

from app.workloads import ml_core
from app.workloads.base import Field, FileInput, JobView, Plan, PlanError, Step, TaskSpec, VerificationError, Workload, parse_fields

COMMON_FIELDS = [
    Field("target_column", "Target column", "text", "", help="Name of the column to predict. Leave empty for the last column."),
    Field("task", "Problem type", "select", "auto", options=[
        {"value": "auto", "label": "Detect automatically"},
        {"value": "classification", "label": "Classification (categories)"},
        {"value": "regression", "label": "Regression (numbers)"},
    ]),
]

CSV_INPUT = FileInput(
    label="Training data (.csv)",
    accept=[".csv"],
    help="A header row, numeric feature columns and one target column. Up to 200,000 rows.",
)


def _prepare(p: dict[str, Any], input_path: Optional[Path], workdir: Path) -> tuple[dict, dict, dict, dict[str, tuple[Path, str]]]:
    if input_path is None:
        raise PlanError("Upload a CSV file.")
    try:
        table = ml_core.load_table(input_path, p["target_column"], p["task"])
    except ValueError as exc:
        raise PlanError(str(exc))
    train, val, meta = ml_core.split_and_scale(table, p["validation_split"], p["seed"])
    if len(train["x"]) < 10:
        raise PlanError("Not enough rows left for training after the validation split.")
    val_path = workdir / "validation.npz"
    ml_core.save_dataset(val_path, val, meta)
    return train, val, meta, {"val": (val_path, "validation.npz")}


def _parse_list(text: str, kind: type, label: str, lo: float, hi: float, limit: int) -> list:
    try:
        values = [kind(v) for v in text.replace(";", ",").split(",") if v.strip()]
    except ValueError:
        raise PlanError(f"{label}: enter numbers separated by commas.")
    if not values:
        raise PlanError(f"{label}: enter at least one value.")
    if len(values) > limit:
        raise PlanError(f"{label}: at most {limit} values.")
    for v in values:
        if not (lo <= v <= hi):
            raise PlanError(f"{label}: values must be between {lo:g} and {hi:g}.")
    return sorted(set(values))


def _metric_key(meta: dict) -> str:
    return "accuracy" if meta["task"] == "classification" else "rmse"


def _better(meta: dict, metrics: dict) -> float:
    return -metrics["accuracy"] if meta["task"] == "classification" else metrics["rmse"]


class MLSweep(Workload):
    id = "ml_sweep"
    title = "Model training: hyperparameter sweep"
    category = "Machine learning"
    tagline = "Train dozens of model variants at once and keep the best one."
    description = (
        "Upload a CSV and choose learning rates and model sizes. Every combination trains as "
        "its own model on a different machine, for up to 5,000 epochs. LendR scores each model "
        "on held-out data that lenders never see and returns a leaderboard with the best model."
    )
    icon = "flask"
    unit = "training unit"
    unit_plural = "training units"
    unit_price = 1.0
    requires = ["numpy"]
    verification = "Every model scored on a hidden validation set; each reported training loss recomputed by LendR"
    outputs = "Leaderboard, loss curves, the best model (.npz) and a JSON report"
    use_cases = ["Coursework and research models", "Finding the right learning rate", "Comparing model sizes"]
    file_input = CSV_INPUT
    fields = COMMON_FIELDS + [
        Field("learning_rates", "Learning rates", "text", "0.1, 0.03, 0.01", help="Comma-separated, e.g. 0.1, 0.01, 0.001"),
        Field("hidden_sizes", "Hidden layer sizes", "text", "0, 32, 128", help="0 = linear model. Comma-separated."),
        Field("epochs", "Epochs per model", "int", 200, min=1, max=5000),
        Field("batch_size", "Batch size", "int", 64, min=1, max=8192, advanced=True),
        Field("validation_split", "Validation share", "float", 0.2, min=0.05, max=0.5, advanced=True),
        Field("seed", "Random seed", "int", 7, min=0, max=2**31 - 1, advanced=True),
    ]

    def plan(self, params: dict[str, Any], input_path: Optional[Path], input_filename: str, workdir: Path) -> Plan:
        p = parse_fields(self.fields, params)
        lrs = _parse_list(p["learning_rates"], float, "Learning rates", 1e-6, 10.0, 12)
        hiddens = _parse_list(p["hidden_sizes"], int, "Hidden layer sizes", 0, 1024, 8)
        configs = [{"lr": lr, "hidden": h} for lr, h in itertools.product(lrs, hiddens)]
        if len(configs) > 64:
            raise PlanError("At most 64 combinations per sweep.")
        train, _val, meta, files = _prepare(p, input_path, workdir)
        train_path = workdir / "train.npz"
        ml_core.save_dataset(train_path, train, meta)
        files["train"] = (train_path, "train.npz")
        n = len(train["x"])
        tasks = []
        for i, cfg in enumerate(configs):
            work = p["epochs"] * n * (1 + cfg["hidden"] / 32)
            tasks.append(TaskSpec(
                input={"op": "train", "index": i, "config": cfg, "epochs": p["epochs"], "batch_size": p["batch_size"],
                       "seed": p["seed"] + i, "assets": {"train": "file:train"}},
                units=max(1, math.ceil(work / 200_000)), phase="train", requires=["numpy"], timeout=6 * 3600,
            ))
        return Plan(
            params={**p, "learning_rates": lrs, "hidden_sizes": hiddens, "task": meta["task"],
                    "rows_train": n, "rows_validation": len(_val["x"]), "features": meta["n_in"]},
            tasks=tasks, files=files,
            state={"val": "file:val", "train": "file:train"},
            summary=f"{len(configs)} models × {p['epochs']} epochs on {n:,} rows",
        )

    def advance(self, view: JobView, workdir: Path) -> Step:
        val, meta = ml_core.load_dataset(view.path(view.state["val"]))
        train, _ = ml_core.load_dataset(view.path(view.state["train"]))
        sample = _sample(train, 2000, seed=1)
        board, unpaid = [], []
        best_path: Optional[Path] = None
        best_score = math.inf
        for rec in sorted(view.in_phase("train"), key=lambda r: r.input["index"]):
            model_path = rec.files.get("model")
            try:
                if model_path is None:
                    raise ValueError("no model file")
                params = ml_core.load_params(model_path)
                expected = ml_core.init_params(meta["n_in"], rec.input["config"]["hidden"], meta["n_out"], 0)
                if not ml_core.same_shapes(params, expected):
                    raise ValueError("wrong model shape")
                actual = ml_core.evaluate(params, sample, meta)["loss"]
                reported = float(rec.output.get("final_train_loss", math.inf))
                # The reported loss is a moving average over minibatches; allow slack.
                if not math.isfinite(reported) or abs(reported - actual) > 0.1 + 0.35 * actual:
                    raise ValueError(f"reported loss {reported:.4f} vs recomputed {actual:.4f}")
            except ValueError as exc:
                unpaid.append(rec.id)
                board.append({"config": rec.input["config"], "status": "rejected", "reason": str(exc)})
                continue
            metrics = ml_core.evaluate(params, val, meta)
            score = _better(meta, metrics)
            board.append({"config": rec.input["config"], "status": "verified", "validation": metrics,
                          "train_loss": round(actual, 6), "history": rec.output.get("history", [])})
            if score < best_score:
                best_score, best_path = score, model_path
        if best_path is None:
            raise VerificationError("No model passed verification.", unpaid)
        key = _metric_key(meta)
        board.sort(key=lambda b: (b["status"] != "verified", _better(meta, b["validation"]) if b["status"] == "verified" else 0))
        best = board[0]
        out_model = workdir / "best-model.npz"
        params = ml_core.load_params(best_path)
        ml_core.save_params(out_model, params, {**meta, "config": best["config"]})
        report = workdir / "sweep-report.json"
        report.write_text(json.dumps({"metric": key, "meta": meta, "leaderboard": board}, indent=1), encoding="utf-8")
        return Step(
            result={
                "task": meta["task"],
                "metric": key,
                "best_config": best["config"],
                "best_validation": best["validation"],
                "leaderboard": [{k: v for k, v in b.items()} for b in board],
                "models_trained": len(board),
                "rejected": len(unpaid),
                "verified": True,
            },
            result_files=[(out_model, "best-model.npz", "result"), (report, "sweep-report.json", "result")],
            unpaid_task_ids=unpaid,
        )


class MLDistributed(Workload):
    id = "ml_distributed"
    title = "Model training: distributed (multi-machine)"
    category = "Machine learning"
    tagline = "Train one model across many machines in synchronised rounds."
    description = (
        "Trains a single neural network on many machines at once. Each machine trains on its "
        "own slice of your data for hundreds of steps, then sends only the weight changes; LendR "
        "averages them each round. Bad or outlier updates are rejected, and machines can join "
        "or leave between rounds."
    )
    icon = "network"
    unit = "training unit"
    unit_plural = "training units"
    unit_price = 1.0
    requires = ["numpy"]
    verification = "Outlier updates rejected each round; every round scored on a hidden validation set"
    outputs = "The trained model (.npz), per-round validation history and a JSON report"
    use_cases = ["Training on a large dataset fast", "Long training runs (thousands of epochs)", "Research on federated-style training"]
    file_input = CSV_INPUT
    fields = COMMON_FIELDS + [
        Field("hidden", "Hidden layer size", "int", 64, min=0, max=1024),
        Field("workers", "Machines per round", "int", 4, min=2, max=32),
        Field("rounds", "Rounds", "int", 20, min=1, max=500),
        Field("local_steps", "Local steps per round", "int", 200, min=10, max=5000),
        Field("inner_lr", "Learning rate", "float", 0.05, min=1e-5, max=5.0),
        Field("batch_size", "Batch size", "int", 64, min=1, max=8192, advanced=True),
        Field("outer_lr", "Outer learning rate", "float", 0.7, min=0.05, max=2.0, advanced=True),
        Field("outer_momentum", "Outer momentum", "float", 0.9, min=0.0, max=0.99, advanced=True),
        Field("validation_split", "Validation share", "float", 0.2, min=0.05, max=0.5, advanced=True),
        Field("seed", "Random seed", "int", 7, min=0, max=2**31 - 1, advanced=True),
    ]

    def _units(self, p: dict[str, Any]) -> int:
        return max(1, math.ceil(p["local_steps"] * p["batch_size"] * (1 + p["hidden"] / 32) / 200_000))

    def plan(self, params: dict[str, Any], input_path: Optional[Path], input_filename: str, workdir: Path) -> Plan:
        p = parse_fields(self.fields, params)
        train, val, meta, files = _prepare(p, input_path, workdir)
        n = len(train["x"])
        k = p["workers"]
        if n < k * 5:
            raise PlanError(f"Not enough training rows for {k} machines (need at least {k * 5}).")
        rng = np.random.default_rng(p["seed"])
        order = rng.permutation(n)
        for i, part in enumerate(np.array_split(order, k)):
            path = workdir / f"shard-{i}.npz"
            ml_core.save_dataset(path, {"x": train["x"][part], "y": train["y"][part]}, meta)
            files[f"shard{i}"] = (path, f"shard-{i}.npz")
        w0 = ml_core.init_params(meta["n_in"], p["hidden"], meta["n_out"], p["seed"])
        w_path = workdir / "weights-0.npz"
        ml_core.save_params(w_path, w0)
        files["w0"] = (w_path, "weights-0.npz")
        epochs_equiv = p["rounds"] * p["local_steps"] * p["batch_size"] / max(1, n / k)
        units = self._units(p)
        state = {"round": 1, "weights": "file:w0", "momentum": None, "history": [], "val": "file:val",
                 "shards": [f"file:shard{i}" for i in range(k)]}
        return Plan(
            params={**p, "task": meta["task"], "rows_train": n, "rows_validation": len(val["x"]),
                    "features": meta["n_in"], "epochs_per_shard": round(epochs_equiv, 1)},
            tasks=self._round_tasks(p, 1, "file:w0", state["shards"], units),
            future_units=[units] * (k * (p["rounds"] - 1)),
            files=files, state=state,
            summary=f"{p['rounds']} rounds × {k} machines (≈{epochs_equiv:,.0f} epochs over each shard)",
        )

    def _round_tasks(self, p: dict[str, Any], rnd: int, weights_ref: str, shards: list[str], units: int) -> list[TaskSpec]:
        return [
            TaskSpec(
                input={"op": "local_train", "round": rnd, "shard": i, "hidden": p["hidden"], "steps": p["local_steps"],
                       "batch_size": p["batch_size"], "lr": p["inner_lr"], "seed": p["seed"] + rnd * 1000 + i,
                       "assets": {"weights": weights_ref, "shard": shards[i]}},
                units=units, phase="round", requires=["numpy"], timeout=6 * 3600,
            )
            for i in range(len(shards))
        ]

    def advance(self, view: JobView, workdir: Path) -> Step:
        p, st = view.params, dict(view.state)
        rnd = int(st["round"])
        val, meta = ml_core.load_dataset(view.path(st["val"]))
        weights = ml_core.load_params(view.path(st["weights"]))
        records = [r for r in view.in_phase("round") if r.input.get("round") == rnd]

        deltas, ids, unpaid = [], [], []
        for rec in records:
            try:
                d = ml_core.load_params(rec.files["delta"]) if "delta" in rec.files else None
                if d is None or not ml_core.same_shapes(d, weights):
                    raise ValueError("bad delta")
                deltas.append(ml_core.flatten(d))
                ids.append(rec.id)
            except ValueError:
                unpaid.append(rec.id)
        accepted, rejected = _filter_outliers(deltas)
        unpaid += [ids[i] for i in rejected]
        if not accepted:
            raise VerificationError(f"Round {rnd}: every update was rejected.", unpaid)

        w = ml_core.flatten(weights).astype(np.float64)
        mean_delta = np.mean([deltas[i] for i in accepted], axis=0)
        g = -mean_delta  # outer "gradient": how far the average local model moved
        mom_ref = st.get("momentum")
        v = np.load(view.path(mom_ref)) if mom_ref else np.zeros_like(w)
        v = p["outer_momentum"] * v + g
        w = w - p["outer_lr"] * (g + p["outer_momentum"] * v)  # Nesterov
        new_params = ml_core.unflatten(w, weights)
        metrics = ml_core.evaluate(new_params, val, meta)
        history = list(st.get("history", [])) + [{
            "round": rnd, "validation": metrics, "accepted": len(accepted), "rejected": len(rejected) + (len(records) - len(ids)),
            "local_loss": round(float(np.mean([float(r.output.get("final_loss", 0)) for r in records])), 6),
        }]

        w_path = workdir / f"weights-{rnd}.npz"
        ml_core.save_params(w_path, new_params)
        m_path = workdir / f"momentum-{rnd}.npy"
        with open(m_path, "wb") as fh:
            np.save(fh, v)

        if rnd < p["rounds"]:
            nxt = rnd + 1
            st.update(round=nxt, weights=f"file:w{rnd}", momentum=f"file:m{rnd}", history=history)
            return Step(
                tasks=self._round_tasks(p, nxt, f"file:w{rnd}", st["shards"], self._units(p)),
                phase=f"round {nxt}/{p['rounds']}",
                state=st,
                files={f"w{rnd}": (w_path, f"weights-{rnd}.npz"), f"m{rnd}": (m_path, f"momentum-{rnd}.npy")},
                unpaid_task_ids=unpaid,
            )

        final = workdir / "model.npz"
        shutil.copyfile(w_path, final)
        ml_core.save_params(final, new_params, {**meta, "hidden": p["hidden"]})
        report = workdir / "training-report.json"
        report.write_text(json.dumps({"meta": meta, "history": history}, indent=1), encoding="utf-8")
        best = min(history, key=lambda h: _better(meta, h["validation"]))
        return Step(
            result={
                "task": meta["task"],
                "metric": _metric_key(meta),
                "rounds": rnd,
                "final_validation": metrics,
                "best_round": best["round"],
                "history": history,
                "verified": True,
            },
            result_files=[(final, "model.npz", "result"), (report, "training-report.json", "result")],
            unpaid_task_ids=unpaid,
        )


def _filter_outliers(deltas: list[np.ndarray]) -> tuple[list[int], list[int]]:
    """Reject updates that point away from the coordinate-wise median or are far
    larger than typical (a robust aggregation step against faulty or dishonest machines)."""
    if len(deltas) <= 2:
        return [i for i, d in enumerate(deltas) if np.isfinite(d).all()], [i for i, d in enumerate(deltas) if not np.isfinite(d).all()]
    stack = np.stack(deltas)
    median = np.median(stack, axis=0)
    m_norm = float(np.linalg.norm(median)) or 1e-12
    norms = np.linalg.norm(stack, axis=1)
    typical = float(np.median(norms)) or 1e-12
    accepted, rejected = [], []
    for i, d in enumerate(stack):
        cos = float(d @ median) / (float(norms[i]) * m_norm + 1e-12)
        if not np.isfinite(d).all() or cos < 0.0 or norms[i] > 5.0 * typical:
            rejected.append(i)
        else:
            accepted.append(i)
    return accepted, rejected


def _sample(data: dict, n: int, seed: int) -> dict:
    if len(data["x"]) <= n:
        return data
    idx = np.random.default_rng(seed).choice(len(data["x"]), n, replace=False)
    return {"x": data["x"][idx], "y": data["y"][idx]}
