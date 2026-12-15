"""Workload plugin logic without workers: planning, verification phases, merging.

Blender and Whisper need their tools on a lender's machine, so their coordinator
side (verification copies, tie-breaks, transcript merge) is exercised here with
simulated task outputs.
"""

import io
import zipfile
from pathlib import Path

import pytest

from app.workloads import REGISTRY, JobView, PlanError, TaskRecord, VerificationError, task_price


def _png(color, size=(32, 24)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def _frames_zip(path: Path, frames: range, color=(10, 20, 30)) -> Path:
    with zipfile.ZipFile(path, "w") as zf:
        for f in frames:
            zf.writestr(f"frame_{f:05d}.png", _png(color))
    return path


def _rec(id_, idx, phase, inp, out=None, files=None, user="u1"):
    files = files or {}
    return TaskRecord(id=id_, index=idx, phase=phase, input=inp, output=out or {}, node_id=f"n-{user}",
                      node_user_id=user, files=files, file_ids={k: f"asset-{id_}-{k}" for k in files})


def test_task_price_is_monotonic_and_covers_reservation():
    assert task_price(3, 5.0, 1.0) == 15
    assert task_price(1, 1.0, 0.25) == 1
    for units in (1, 7, 30):
        for low, high in ((0.25, 0.5), (0.5, 1.0), (1.0, 1.5), (1.5, 5.0)):
            assert task_price(units, 4.0, low) <= task_price(units, 4.0, high)


def test_blender_plan_and_verification_flow(tmp_path: Path):
    w = REGISTRY["blender_render"]
    blend = tmp_path / "scene.blend"
    blend.write_bytes(b"BLENDER-v402" + b"\0" * 100)
    plan = w.plan({"frame_start": 1, "frame_end": 10, "frames_per_task": 4}, blend, "scene.blend", tmp_path)
    assert [t.units for t in plan.tasks] == [4, 4, 2]
    assert plan.future_units == [1, 1, 1]
    with pytest.raises(PlanError):
        w.plan({}, blend, "scene.txt", tmp_path)

    params = plan.params
    renders = [
        _rec(f"r{i}", i, "render", t.input, files={"frames": _frames_zip(tmp_path / f"c{i}.zip", range(t.input["frame_start"], t.input["frame_end"] + 1))}, user=f"owner{i}")
        for i, t in enumerate(plan.tasks)
    ]
    view = JobView(id="job1", user_id="sub", params=params, state={}, records=renders, input_path=blend, input_filename="scene.blend")
    step = w.advance(view, tmp_path)
    assert step.phase == "verify" and len(step.tasks) == 1
    frame = step.state["verify_frame"]
    original = next(r for r in renders if r.id == step.state["original_task"])
    assert step.tasks[0].exclude_user_id == original.node_user_id

    # A matching verification render: next step is the MP4 preview.
    verify = _rec("v", 3, "verify", step.tasks[0].input, files={"frames": _frames_zip(tmp_path / "v.zip", range(frame, frame + 1))}, user="other")
    view.records.append(verify)
    view.state = step.state
    step = w.advance(view, tmp_path)
    assert step.phase == "preview" and step.tasks[0].requires == ["ffmpeg"]

    view.state = step.state
    preview = _rec("p", 4, "preview", step.tasks[0].input, files={"preview": tmp_path / "c0.zip"})
    view.records.append(preview)
    final = w.advance(view, tmp_path)
    assert final.result["frames"] == 10 and final.result["verified"]
    assert any(name == "frames.zip" for _, name, _ in final.result_files)
    assert ("asset-p-preview", "result") in final.result_asset_ids


def test_blender_tiebreak_blames_the_original(tmp_path: Path):
    w = REGISTRY["blender_render"]
    blend = tmp_path / "s.blend"
    blend.write_bytes(b"BLENDER" + b"\0" * 10)
    plan = w.plan({"frame_start": 1, "frame_end": 2, "frames_per_task": 2, "make_preview": False}, blend, "s.blend", tmp_path)
    bad = _rec("r0", 0, "render", plan.tasks[0].input, files={"frames": _frames_zip(tmp_path / "bad.zip", range(1, 3), color=(255, 255, 255))}, user="cheat")
    view = JobView(id="j", user_id="s", params=plan.params, state={}, records=[bad], input_path=blend, input_filename="s.blend")
    step = w.advance(view, tmp_path)
    frame = step.state["verify_frame"]
    view.state = step.state
    view.records.append(_rec("v", 1, "verify", step.tasks[0].input, files={"frames": _frames_zip(tmp_path / "v.zip", range(frame, frame + 1))}, user="honest1"))
    step = w.advance(view, tmp_path)
    assert step.phase == "tiebreak"
    assert set(step.tasks[0].input["exclude_users"]) == {"cheat", "honest1"}
    view.state = step.state
    view.records.append(_rec("t", 2, "tiebreak", step.tasks[0].input, files={"frames": _frames_zip(tmp_path / "t.zip", range(frame, frame + 1))}, user="honest2"))
    with pytest.raises(VerificationError) as err:
        w.advance(view, tmp_path)
    assert err.value.bad_task_ids == ["r0"]


def test_transcription_verify_and_merge(tmp_path: Path):
    w = REGISTRY["audio_transcribe"]
    audio = tmp_path / "talk.mp3"
    audio.write_bytes(b"ID3" + b"\0" * 10)
    plan = w.plan({"duration_seconds": 650, "segment_seconds": 300}, audio, "talk.mp3", tmp_path)
    assert len(plan.tasks) == 3 and [t.units for t in plan.tasks] == [5, 5, 1]
    texts = ["hello everyone and welcome to the lecture", "today we discuss distributed computing", "thank you"]
    parts = [
        _rec(f"t{i}", i, "transcribe", t.input, out={"segments": [{"start": t.input["start"], "end": t.input["start"] + 5, "text": texts[i]}], "language": "en"}, user=f"u{i}")
        for i, t in enumerate(plan.tasks)
    ]
    view = JobView(id="jt", user_id="s", params=plan.params, state={}, records=parts, input_path=audio, input_filename="talk.mp3")
    step = w.advance(view, tmp_path)
    assert step.phase == "verify"
    orig = next(r for r in parts if r.id == step.state["original_task"])
    view.state = step.state
    view.records.append(_rec("v", 3, "verify", step.tasks[0].input, out=dict(orig.output), user="checker"))
    final = w.advance(view, tmp_path)
    assert final.result["words"] == sum(len(t.split()) for t in texts)
    names = {name for _, name, _ in final.result_files}
    assert names == {"transcript.txt", "subtitles.srt", "transcript.json"}
    srt = next(p for p, name, _ in final.result_files if name == "subtitles.srt").read_text(encoding="utf-8")
    assert "00:05:00,000 --> 00:05:05,000" in srt

    # A very different second transcription fails the job and blames the original.
    view.records[-1] = _rec("v", 3, "verify", step.tasks[0].input, out={"segments": [{"start": 0, "end": 1, "text": "completely unrelated words here"}]}, user="checker")
    with pytest.raises(VerificationError) as err:
        w.advance(view, tmp_path)
    assert err.value.bad_task_ids == [orig.id]


def test_image_plan_rejects_bad_input(tmp_path: Path):
    w = REGISTRY["image_batch"]
    empty = tmp_path / "empty.zip"
    with zipfile.ZipFile(empty, "w") as zf:
        zf.writestr("notes.txt", "hi")
    with pytest.raises(PlanError):
        w.plan({}, empty, "empty.zip", tmp_path)
    with pytest.raises(PlanError):
        w.plan({"max_size": 10}, empty, "empty.zip", tmp_path)


def test_ml_plan_validates_csv(tmp_path: Path):
    w = REGISTRY["ml_sweep"]
    bad = tmp_path / "bad.csv"
    bad.write_text("a,label\nx,1\n", encoding="utf-8")
    with pytest.raises(PlanError):
        w.plan({}, bad, "bad.csv", tmp_path)
    good = tmp_path / "good.csv"
    good.write_text("a,b,y\n" + "\n".join(f"{i},{i % 3},{i % 2}" for i in range(60)), encoding="utf-8")
    plan = w.plan({"learning_rates": "0.1,0.01", "hidden_sizes": "0", "epochs": 5}, good, "good.csv", tmp_path)
    assert len(plan.tasks) == 2 and plan.params["task"] == "classification"
    with pytest.raises(PlanError):
        w.plan({"learning_rates": "abc"}, good, "good.csv", tmp_path)
