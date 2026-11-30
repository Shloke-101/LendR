"""Strictly allowlisted mathematical workload executor with isolated temp directories."""

import hashlib
import tempfile
import time
from pathlib import Path
from typing import Any

ALLOWED_WORKLOADS = frozenset(
    {"parallel_sum_squares", "cpu_benchmark", "batch_numerical"}
)


def execute_task(workload_type: str, input_data: dict[str, Any]) -> dict[str, Any]:
    """Execute one approved mathematical task inside an isolated temporary directory."""
    if workload_type not in ALLOWED_WORKLOADS:
        raise ValueError(f"Rejected unsupported workload: {workload_type}")

    start_time = time.perf_counter()

    # Create an isolated temporary working directory and always clean it up
    with tempfile.TemporaryDirectory(prefix="lendr-worker-") as tmp_dir:
        scratch_path = Path(tmp_dir)

        if workload_type == "parallel_sum_squares":
            range_start = int(input_data["start"])
            range_end = int(input_data["end"])
            if range_start < 0 or range_end < range_start:
                raise ValueError("Invalid sum-of-squares bounds.")
            if (range_end - range_start + 1) > 50_000_000:
                raise ValueError("Task range exceeds safety limit.")

            partial_sum = 0
            for x in range(range_start, range_end + 1):
                partial_sum += x * x

            duration_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
            # Touch isolated scratch verification marker (cleaned on context exit)
            (scratch_path / "result.meta").write_text(str(duration_ms), encoding="utf-8")
            return {
                "partial_sum": str(partial_sum),
                "duration_ms": duration_ms,
                "range": [range_start, range_end],
            }

        if workload_type == "cpu_benchmark":
            iterations = int(input_data["iterations"])
            chunk_index = int(input_data.get("chunk_index", 0))
            if iterations < 1 or iterations > 5_000_000:
                raise ValueError("Benchmark iteration count out of bounds.")

            acc = f"lendr-bench-{chunk_index}".encode("utf-8")
            for i in range(iterations):
                acc = hashlib.sha256(acc + i.to_bytes(4, "little")).digest()

            duration_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
            return {
                "iterations": iterations,
                "digest": acc.hex(),
                "duration_ms": duration_ms,
            }

        if workload_type == "batch_numerical":
            offset = int(input_data["offset"])
            length = int(input_data["length"])
            seed = int(input_data.get("seed", 42))
            if length < 1 or length > 2_000_000 or offset < 0:
                raise ValueError("Batch numerical slice out of bounds.")

            partial_norm_sq = 0
            for idx in range(offset, offset + length):
                val = ((idx * 1103515245 + seed) >> 16) & 0xFFFF
                partial_norm_sq += val * val

            duration_ms = round((time.perf_counter() - start_time) * 1000.0, 2)
            return {
                "partial_norm_sq": str(partial_norm_sq),
                "length": length,
                "duration_ms": duration_ms,
            }

    raise ValueError(f"Unhandled workload_type: {workload_type}")

