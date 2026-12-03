"""Runner tests: image batches, video encode + merge, ML training (no Blender/Whisper here)."""

import io
import zipfile
from pathlib import Path

import numpy as np
import pytest

import ml_core
import runners
from sandbox import native_ffmpeg, run_tool


def _png(color, size=(64, 48)) -> bytes:
    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, "PNG")
    return buf.getvalue()


def test_image_batch_runner(tmp_path: Path):
    batch = tmp_path / "batch.zip"
    with zipfile.ZipFile(batch, "w") as zf:
        zf.writestr("a/red.png", _png((255, 0, 0), (400, 200)))
        zf.writestr("blue.png", _png((0, 0, 255)))
    work = tmp_path / "work"
    work.mkdir()
    out, uploads = runners.run(
        "image_batch",
        {"op": {"max_size": 100, "format": "jpeg", "quality": 80, "grayscale": False}, "count": 2},
        {"batch": batch}, work, 60,
    )
    assert out["count"] == 2
    from PIL import Image

    with zipfile.ZipFile(uploads["output"][0]) as zf:
        assert sorted(zf.namelist()) == ["a/red.jpg", "blue.jpg"]
        with Image.open(io.BytesIO(zf.read("a/red.jpg"))) as im:
            assert im.format == "JPEG" and im.size == (100, 50)


@pytest.mark.skipif(native_ffmpeg() is None, reason="FFmpeg not available")
def test_video_encode_and_merge(tmp_path: Path):
    src_dir = tmp_path / "src"
    src_dir.mkdir()
    run_tool("ffmpeg", ["-hide_banner", "-nostdin", "-y", "-loglevel", "error",
                        "-f", "lavfi", "-i", "testsrc=size=320x240:rate=24", "-f", "lavfi", "-i", "sine=frequency=440",
                        "-t", "6", "-c:v", "libx264", "-pix_fmt", "yuv420p", "-c:a", "aac", "-shortest", "clip.mp4"],
             src_dir, timeout=120)
    source = src_dir / "clip.mp4"
    segments = {}
    for i, (start, dur) in enumerate([(0, 3), (3, 3)]):
        work = tmp_path / f"w{i}"
        work.mkdir()
        copy = work / "in-source.mp4"
        copy.write_bytes(source.read_bytes())
        out, up = runners.run("video_transcode", {"op": "encode", "index": i, "start": start, "duration": dur,
                                                  "codec": "h264", "height": 120, "crf": 28}, {"source": copy}, work, 300)
        assert abs(out["duration"] - dur) < 0.5, out
        assert abs(out["source_duration"] - 6) < 0.5
        keep = tmp_path / f"seg{i}.mp4"
        keep.write_bytes(up["segment"][0].read_bytes())
        segments[f"seg{i:04d}"] = keep
    work = tmp_path / "merge"
    work.mkdir()
    copy = work / "in-source.mp4"
    copy.write_bytes(source.read_bytes())
    out, up = runners.run("video_transcode", {"op": "merge", "count": 2, "output_name": "clip-h264.mp4"},
                          {"source": copy, **segments}, work, 300)
    assert abs(out["duration"] - 6) < 0.5, out
    assert up["video"][1] == "clip-h264.mp4" and "poster" in up


def test_ml_train_and_local_train(tmp_path: Path):
    rng = np.random.default_rng(0)
    x = rng.standard_normal((300, 3)).astype(np.float32)
    y = (x[:, 0] + x[:, 1] > 0).astype(np.int64)
    meta = {"task": "classification", "n_in": 3, "n_out": 2}
    data_path = tmp_path / "train.npz"
    ml_core.save_dataset(data_path, {"x": x, "y": y}, meta)
    work = tmp_path / "w"
    work.mkdir()
    out, up = runners.run("ml_sweep", {"op": "train", "config": {"lr": 0.1, "hidden": 8}, "epochs": 30,
                                       "batch_size": 32, "seed": 1}, {"train": data_path}, work, 300)
    params = ml_core.load_params(up["model"][0])
    assert ml_core.evaluate(params, {"x": x, "y": y}, meta)["accuracy"] > 0.9
    assert out["final_train_loss"] < 0.4

    w0 = tmp_path / "w0.npz"
    ml_core.save_params(w0, ml_core.init_params(3, 8, 2, 0))
    work2 = tmp_path / "w2"
    work2.mkdir()
    out, up = runners.run("ml_distributed", {"op": "local_train", "steps": 50, "batch_size": 32, "lr": 0.1, "seed": 2},
                          {"shard": data_path, "weights": w0}, work2, 300)
    delta = ml_core.load_params(up["delta"][0])
    assert ml_core.same_shapes(delta, ml_core.load_params(w0))
    assert float(np.abs(ml_core.flatten(delta)).sum()) > 0
