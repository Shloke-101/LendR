"""Unit tests for worker hardware detection, workload execution, and reconnect logic."""

import asyncio
from unittest.mock import patch

import pytest

from communication import WorkerCommunicationClient
from executor import execute_task
from hardware import check_resource_limits, collect_hardware_snapshot


def test_hardware_detection_snapshot():
    snap = collect_hardware_snapshot("test-device")
    payload = snap.to_connect_payload()
    assert set(payload) >= {"operating_system", "cpu_model", "cpu_cores", "total_ram"}
    assert snap.cpu_cores >= 1
    assert snap.total_ram > 0
    assert snap.available_ram >= 0
    assert len(snap.operating_system) > 0
    assert len(snap.cpu_model) > 0


def test_resource_limits_guard():
    with patch("hardware.psutil.cpu_percent", return_value=95.0):
        ok, reason = check_resource_limits(80, 90)
        assert ok is False
        assert "CPU usage" in reason


def test_execute_supported_workloads_and_reject_arbitrary():
    res_sq = execute_task("parallel_sum_squares", {"start": 1, "end": 10})
    assert res_sq["partial_sum"] == "385"

    res_bench = execute_task("cpu_benchmark", {"iterations": 100, "chunk_index": 0})
    assert res_bench["iterations"] == 100
    assert len(res_bench["digest"]) == 64

    res_batch = execute_task("batch_numerical", {"offset": 0, "length": 100, "seed": 7})
    assert int(res_batch["partial_norm_sq"]) > 0

    with pytest.raises(ValueError, match="Rejected unsupported workload"):
        execute_task("arbitrary_shell", {"cmd": "whoami"})


@pytest.mark.asyncio
async def test_worker_reconnects_after_connection_failure():
    client = WorkerCommunicationClient(
        api_url="http://127.0.0.1:9999",
        connect_key="00000000-0000-0000-0000-000000000000.secret",
    )
    assert client.ws_url == "ws://127.0.0.1:9999"

    attempts = {"count": 0}

    def _failing_connect(*_args, **_kwargs):
        attempts["count"] += 1
        raise ConnectionRefusedError("simulated network outage")

    events: list[str] = []
    with patch("communication.websockets.connect", side_effect=_failing_connect):
        with pytest.raises(ConnectionRefusedError):
            await asyncio.wait_for(
                client.run_forever(
                    on_event=events.append,
                    max_reconnect_attempts=2,
                ),
                timeout=5.0,
            )
    assert attempts["count"] == 2
    assert len(events) == 2
    assert "reconnecting" in events[0]
