"""Allowlisted distributed workloads, task splitting, and mathematical verification."""

import hashlib
import random
from typing import Any

from fastapi import HTTPException, status

from app.config import get_settings

MAX_CHUNKS = 64
MAX_SUM_SQUARES_SPAN = 50_000_000
MAX_BENCHMARK_ITERATIONS = 5_000_000
MAX_BATCH_VECTOR_SIZE = 2_000_000


def closed_form_sum_squares(start: int, end: int) -> int:
    """Compute exact sum of k^2 for k in [start, end] in O(1) for verification."""
    def prefix_sum_squares(n: int) -> int:
        if n <= 0:
            return 0
        return (n * (n + 1) * (2 * n + 1)) // 6

    if start > end:
        return 0
    if start >= 1:
        return prefix_sum_squares(end) - prefix_sum_squares(start - 1)
    # Handle negative or zero start if ever passed
    if end <= 0:
        return prefix_sum_squares(-start) - prefix_sum_squares(-end - 1)
    return prefix_sum_squares(-start) + prefix_sum_squares(end)


def compute_benchmark_digest(chunk_index: int, iterations: int) -> str:
    """Reference implementation of the cpu_benchmark chunk (must match the worker)."""
    acc = f"lendr-bench-{chunk_index}".encode("utf-8")
    for i in range(iterations):
        acc = hashlib.sha256(acc + i.to_bytes(4, "little")).digest()
    return acc.hex()


def compute_batch_norm_sq(offset: int, length: int, seed: int) -> int:
    """Reference implementation of a batch_numerical chunk (must match the worker)."""
    total = 0
    for idx in range(offset, offset + length):
        val = ((idx * 1103515245 + seed) >> 16) & 0xFFFF
        total += val * val
    return total


def split_lp_cost(lp_cost: int, task_count: int) -> list[int]:
    """Split a borrower's LP payment across tasks so the shares sum exactly to lp_cost."""
    if task_count <= 0:
        return []
    base, rem = divmod(max(0, lp_cost), task_count)
    return [base + (1 if idx < rem else 0) for idx in range(task_count)]


def get_marketplace_catalog() -> list[dict[str, Any]]:
    """Return predefined, strictly allowlisted workloads."""
    reward = get_settings().demo_lp_reward_per_task
    return [
        {
            "workload_type": "parallel_sum_squares",
            "title": "Parallel Number Computation",
            "description": (
                "Splits a contiguous integer range [start, end] into independent chunks, "
                "computes partial sums of squares across worker nodes, and verifies the "
                "aggregated result against the closed-form formula."
            ),
            "estimated_lp_cost": 40,
            "demo_lp_reward_per_task": reward,
            "default_params": {"start": 1, "end": 1000000, "chunks": 4},
            "verification_method": "Exact closed-form identity S(b) - S(a-1)",
        },
        {
            "workload_type": "cpu_benchmark",
            "title": "CPU Benchmark",
            "description": (
                "Executes deterministic SHA-256 and integer hashing iterations across workers "
                "to measure real node throughput and return reproducible digests."
            ),
            "estimated_lp_cost": 30,
            "demo_lp_reward_per_task": reward,
            "default_params": {"iterations": 200000, "chunks": 4},
            "verification_method": "Coordinator recomputes a random chunk (spot check)",
        },
        {
            "workload_type": "batch_numerical",
            "title": "Batch Numerical Computation",
            "description": (
                "Evaluates deterministic squared L2 norm batches over seeded integer vectors "
                "distributed across connected workers."
            ),
            "estimated_lp_cost": 35,
            "demo_lp_reward_per_task": reward,
            "default_params": {"vector_size": 100000, "chunks": 4, "seed": 42},
            "verification_method": "Coordinator recomputes a random chunk (spot check)",
        },
    ]


def estimate_job_lp_cost(workload_type: str, chunks: int, execution_mode: str) -> int:
    """Calculate LP cost for borrowing workloads; platform_earn/demo_borrow cost 0 LP."""
    if execution_mode != "peer_borrow":
        return 0
    base_per_chunk = {
        "parallel_sum_squares": 10,
        "cpu_benchmark": 8,
        "batch_numerical": 9,
    }.get(workload_type, 10)
    return base_per_chunk * chunks


def build_task_payloads(workload_type: str, raw_params: dict[str, Any]) -> tuple[dict[str, Any], list[dict[str, Any]]]:
    """Validate workload parameters and split a job into deterministic task payloads."""
    if workload_type == "parallel_sum_squares":
        start = int(raw_params.get("start", 1))
        end = int(raw_params.get("end", 100000))
        chunks = int(raw_params.get("chunks", 4))
        if start < 0:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="start must be >= 0.",
            )
        if end < start:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail="end must be >= start.",
            )
        span = end - start + 1
        if span > MAX_SUM_SQUARES_SPAN:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"Range size exceeds MVP limit of {MAX_SUM_SQUARES_SPAN:,}.",
            )
        if chunks < 1 or chunks > MAX_CHUNKS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"chunks must be between 1 and {MAX_CHUNKS}.",
            )
        actual_chunks = min(chunks, span)
        base, rem = divmod(span, actual_chunks)
        tasks = []
        cursor = start
        for idx in range(actual_chunks):
            size = base + (1 if idx < rem else 0)
            chunk_end = cursor + size - 1
            tasks.append(
                {
                    "workload_type": "parallel_sum_squares",
                    "start": cursor,
                    "end": chunk_end,
                }
            )
            cursor = chunk_end + 1
        normalized = {"start": start, "end": end, "chunks": actual_chunks}
        return normalized, tasks

    if workload_type == "cpu_benchmark":
        iterations = int(raw_params.get("iterations", 200000))
        chunks = int(raw_params.get("chunks", 4))
        if iterations < 1000 or iterations > MAX_BENCHMARK_ITERATIONS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"iterations must be between 1,000 and {MAX_BENCHMARK_ITERATIONS:,}.",
            )
        if chunks < 1 or chunks > MAX_CHUNKS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"chunks must be between 1 and {MAX_CHUNKS}.",
            )
        base, rem = divmod(iterations, chunks)
        tasks = []
        for idx in range(chunks):
            count = base + (1 if idx < rem else 0)
            tasks.append(
                {
                    "workload_type": "cpu_benchmark",
                    "chunk_index": idx,
                    "iterations": count,
                }
            )
        return {"iterations": iterations, "chunks": chunks}, tasks

    if workload_type == "batch_numerical":
        vector_size = int(raw_params.get("vector_size", 100000))
        chunks = int(raw_params.get("chunks", 4))
        seed = int(raw_params.get("seed", 42))
        if vector_size < 100 or vector_size > MAX_BATCH_VECTOR_SIZE:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"vector_size must be between 100 and {MAX_BATCH_VECTOR_SIZE:,}.",
            )
        if chunks < 1 or chunks > MAX_CHUNKS:
            raise HTTPException(
                status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
                detail=f"chunks must be between 1 and {MAX_CHUNKS}.",
            )
        base, rem = divmod(vector_size, chunks)
        tasks = []
        offset = 0
        for idx in range(chunks):
            length = base + (1 if idx < rem else 0)
            tasks.append(
                {
                    "workload_type": "batch_numerical",
                    "offset": offset,
                    "length": length,
                    "seed": seed,
                }
            )
            offset += length
        return {"vector_size": vector_size, "chunks": chunks, "seed": seed}, tasks

    raise HTTPException(
        status_code=status.HTTP_400_BAD_REQUEST,
        detail=f"Unsupported workload_type: {workload_type}",
    )


def verify_and_aggregate_job(
    workload_type: str,
    input_params: dict[str, Any],
    task_records: list[tuple[dict[str, Any], dict[str, Any]]],
    *,
    spot_check_index: int | None = None,
) -> dict[str, Any]:
    """Verify completed worker outputs and aggregate the final job result.

    parallel_sum_squares is verified exactly for every chunk via the closed form.
    cpu_benchmark and batch_numerical have no closed form, so the coordinator
    recomputes one randomly chosen chunk (spot check). A worker cannot know which
    chunk will be checked, so returning fabricated output is caught with
    probability >= 1/chunks per job and fails the whole job (no LP is paid).
    """
    if spot_check_index is None and task_records:
        spot_check_index = random.randrange(len(task_records))
    if workload_type == "parallel_sum_squares":
        total_sum = 0
        total_duration_ms = 0.0
        for task_in, task_out in task_records:
            if "partial_sum" not in task_out:
                raise ValueError("Missing partial_sum in task output.")
            partial = int(task_out["partial_sum"])
            expected_chunk = closed_form_sum_squares(
                int(task_in["start"]), int(task_in["end"])
            )
            if partial != expected_chunk:
                raise ValueError(
                    f"Chunk verification failed for [{task_in['start']}, {task_in['end']}]."
                )
            total_sum += partial
            total_duration_ms += float(task_out.get("duration_ms", 0.0))

        expected_total = closed_form_sum_squares(
            int(input_params["start"]), int(input_params["end"])
        )
        if total_sum != expected_total:
            raise ValueError(
                f"Aggregated sum {total_sum} does not match expected {expected_total}."
            )
        return {
            "workload_type": workload_type,
            "start": input_params["start"],
            "end": input_params["end"],
            "total_sum": str(total_sum),
            "verified": True,
            "total_worker_duration_ms": round(total_duration_ms, 2),
        }

    if workload_type == "cpu_benchmark":
        total_iterations = 0
        total_duration_ms = 0.0
        digests: list[str] = []
        for task_in, task_out in task_records:
            if "digest" not in task_out or "iterations" not in task_out:
                raise ValueError("Missing digest or iterations in benchmark output.")
            if int(task_out["iterations"]) != int(task_in["iterations"]):
                raise ValueError("Iteration count mismatch.")
            total_iterations += int(task_out["iterations"])
            total_duration_ms += float(task_out.get("duration_ms", 0.0))
            digests.append(str(task_out["digest"]))
        if task_records and spot_check_index is not None:
            check_in, check_out = task_records[spot_check_index]
            expected = compute_benchmark_digest(
                int(check_in.get("chunk_index", 0)), int(check_in["iterations"])
            )
            if str(check_out["digest"]) != expected:
                raise ValueError(
                    f"Spot check failed: benchmark chunk #{spot_check_index + 1} digest mismatch."
                )
        combined_digest = hashlib.sha256("|".join(digests).encode("utf-8")).hexdigest()
        ops_per_sec = (
            round(total_iterations / (total_duration_ms / 1000.0), 2)
            if total_duration_ms > 0
            else 0.0
        )
        return {
            "workload_type": workload_type,
            "total_iterations": total_iterations,
            "combined_digest": combined_digest,
            "aggregate_ops_per_sec": ops_per_sec,
            "verified": True,
            "total_worker_duration_ms": round(total_duration_ms, 2),
        }

    if workload_type == "batch_numerical":
        total_norm_sq = 0
        total_elements = 0
        total_duration_ms = 0.0
        for task_in, task_out in task_records:
            if "partial_norm_sq" not in task_out:
                raise ValueError("Missing partial_norm_sq in batch_numerical output.")
            total_norm_sq += int(task_out["partial_norm_sq"])
            total_elements += int(task_in["length"])
            total_duration_ms += float(task_out.get("duration_ms", 0.0))
        if task_records and spot_check_index is not None:
            check_in, check_out = task_records[spot_check_index]
            expected = compute_batch_norm_sq(
                int(check_in["offset"]), int(check_in["length"]), int(check_in.get("seed", 42))
            )
            if int(check_out["partial_norm_sq"]) != expected:
                raise ValueError(
                    f"Spot check failed: batch chunk #{spot_check_index + 1} norm mismatch."
                )
        return {
            "workload_type": workload_type,
            "total_elements": total_elements,
            "total_norm_sq": str(total_norm_sq),
            "verified": True,
            "total_worker_duration_ms": round(total_duration_ms, 2),
        }

    raise ValueError(f"Unsupported workload_type: {workload_type}")

