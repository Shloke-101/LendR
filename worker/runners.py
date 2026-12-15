"""Runners for file-based workloads: image batches, video, Blender, transcription, ML.

Each runner receives the task's parameters, its downloaded input files and a scratch
folder, and returns (output data, files to upload). Inputs are parameters only: the
runner builds every command itself.
"""

from __future__ import annotations

import re
import time
import zipfile
from pathlib import Path
from typing import Any, Callable

from sandbox import ToolError, has_nvidia_gpu, run_tool

Uploads = dict[str, tuple[Path, str]]
Result = tuple[dict[str, Any], Uploads]

_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")


def _media_duration(path: Path, workdir: Path) -> float:
    """Read a media file's duration from FFmpeg's header output."""
    try:
        run_tool("ffmpeg", ["-hide_banner", "-nostdin", "-i", path.name], workdir, timeout=120)
        text = ""
    except ToolError as exc:  # ffmpeg exits non-zero when given no output; that's expected
        text = str(exc)
    if not text:
        return 0.0
    m = _DURATION_RE.search(text)
    if not m:
        return 0.0
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def _probe_duration(path: Path, workdir: Path) -> float:
    import subprocess

    from sandbox import native_ffmpeg

    exe = native_ffmpeg()
    if exe is None:
        return _media_duration(path, workdir)
    proc = subprocess.run([exe, "-hide_banner", "-nostdin", "-i", str(path)], capture_output=True, text=True,
                          encoding="utf-8", errors="replace", timeout=120)
    m = _DURATION_RE.search(proc.stderr or "")
    if not m:
        return 0.0
    h, mi, s = m.groups()
    return int(h) * 3600 + int(mi) * 60 + float(s)


def _local(path: Path, workdir: Path, name: str) -> Path:
    """Place an input inside the scratch folder (tools only see that folder)."""
    dest = workdir / name
    if path.resolve() != dest.resolve():
        path.replace(dest)
    return dest


# ------------------------------------------------------------------ images
def image_batch(data: dict[str, Any], inputs: dict[str, Path], workdir: Path, timeout: int) -> Result:
    from image_ops import is_image_name, output_name, process_image

    op = data["op"]
    out_path = workdir / "output.zip"
    count = 0
    with zipfile.ZipFile(inputs["batch"]) as src, zipfile.ZipFile(out_path, "w", zipfile.ZIP_STORED) as out:
        for name in src.namelist():
            if not is_image_name(name):
                continue
            processed, _size = process_image(src.read(name), op)
            out.writestr(output_name(name, op["format"]), processed)
            count += 1
    if count != int(data.get("count", count)):
        raise RuntimeError(f"Expected {data['count']} images, processed {count}.")
    return {"count": count}, {"output": (out_path, "output.zip")}


# ------------------------------------------------------------------ video
def video(data: dict[str, Any], inputs: dict[str, Path], workdir: Path, timeout: int) -> Result:
    if data["op"] == "encode":
        return _video_encode(data, inputs, workdir, timeout)
    if data["op"] == "merge":
        return _video_merge(data, inputs, workdir, timeout)
    raise ValueError(f"Unknown video step {data['op']!r}")


def _codec_args(codec: str, crf: int) -> list[str]:
    if codec == "h265":
        return ["-c:v", "libx265", "-preset", "medium", "-crf", str(crf), "-tag:v", "hvc1",
                "-x265-params", "keyint=48:min-keyint=48:scenecut=0:log-level=error"]
    return ["-c:v", "libx264", "-preset", "medium", "-crf", str(crf),
            "-g", "48", "-keyint_min", "48", "-sc_threshold", "0"]


def _video_encode(data: dict[str, Any], inputs: dict[str, Path], workdir: Path, timeout: int) -> Result:
    src = _local(inputs["source"], workdir, "source" + inputs["source"].suffix)
    out = workdir / f"segment-{int(data['index']):04d}.mp4"
    args = ["-hide_banner", "-nostdin", "-y", "-loglevel", "error",
            "-ss", f"{float(data['start']):.3f}", "-i", src.name, "-t", f"{float(data['duration']):.3f}",
            "-map", "0:v:0", "-an", "-sn", "-dn"]
    height = int(data.get("height") or 0)
    if height:
        args += ["-vf", f"scale=-2:min(ih\\,{height})"]
    args += [*_codec_args(data["codec"], int(data["crf"])), "-pix_fmt", "yuv420p", "-movflags", "+faststart", out.name]
    run_tool("ffmpeg", args, workdir, timeout=timeout)
    return (
        {"duration": round(_probe_duration(out, workdir), 3), "source_duration": round(_probe_duration(src, workdir), 3),
         "size_bytes": out.stat().st_size},
        {"segment": (out, out.name)},
    )


def _video_merge(data: dict[str, Any], inputs: dict[str, Path], workdir: Path, timeout: int) -> Result:
    src = _local(inputs["source"], workdir, "source" + inputs["source"].suffix)
    names = sorted(k for k in inputs if k.startswith("seg"))
    if len(names) != int(data["count"]):
        raise RuntimeError("Some segments are missing.")
    lines = []
    for key in names:
        seg = _local(inputs[key], workdir, f"{key}.mp4")
        lines.append(f"file '{seg.name}'")
    (workdir / "segments.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    out = workdir / "output.mp4"
    run_tool("ffmpeg", [
        "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
        "-f", "concat", "-safe", "0", "-i", "segments.txt", "-i", src.name,
        "-map", "0:v:0", "-map", "1:a:0?", "-c:v", "copy", "-c:a", "aac", "-b:a", "160k",
        "-shortest", "-movflags", "+faststart", out.name,
    ], workdir, timeout=timeout)
    duration = _probe_duration(out, workdir)
    poster = workdir / "poster.jpg"
    uploads: Uploads = {"video": (out, str(data.get("output_name") or "video.mp4"))}
    try:
        run_tool("ffmpeg", ["-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-ss", f"{duration / 2:.2f}",
                            "-i", out.name, "-frames:v", "1", "-vf", "scale=640:-2", poster.name], workdir, timeout=300)
        uploads["poster"] = (poster, "poster.jpg")
    except ToolError:
        pass
    return {"duration": round(duration, 3), "size_bytes": out.stat().st_size}, uploads


# ------------------------------------------------------------------ blender
_BLENDER_SETUP = """
import bpy
s = bpy.context.scene
try:
    s.render.engine = {engine!r}
except TypeError:
    s.render.engine = 'BLENDER_EEVEE'
s.render.resolution_percentage = {pct}
s.render.image_settings.file_format = 'PNG'
if s.render.engine == 'CYCLES':
    s.cycles.seed = 0
    s.cycles.use_animated_seed = False
    if {samples} > 0:
        s.cycles.samples = {samples}
    try:
        prefs = bpy.context.preferences.addons['cycles'].preferences
        for kind in ('OPTIX', 'CUDA', 'HIP', 'METAL', 'ONEAPI'):
            try:
                prefs.compute_device_type = kind
                break
            except TypeError:
                pass
        prefs.get_devices()
        gpus = [d for d in prefs.devices if d.type != 'CPU']
        for d in prefs.devices:
            d.use = True
        s.cycles.device = 'GPU' if gpus else 'CPU'
    except Exception:
        pass
elif {samples} > 0 and hasattr(s, 'eevee'):
    s.eevee.taa_render_samples = {samples}
"""


def blender(data: dict[str, Any], inputs: dict[str, Path], workdir: Path, timeout: int) -> Result:
    if data["op"] == "preview":
        return _blender_preview(data, inputs, workdir, timeout)
    scene = _local(inputs["scene"], workdir, "scene.blend")
    (workdir / "frames").mkdir(exist_ok=True)
    r = data["render"]
    setup = _BLENDER_SETUP.format(engine=r["engine"], pct=int(r["resolution_percent"]), samples=int(r["samples"]))
    a, b = int(data["frame_start"]), int(data["frame_end"])
    run_tool("blender", [
        "-b", scene.name, "--disable-autoexec", "--python-expr", setup,
        "-o", "//frames/frame_#####", "-F", "PNG", "-x", "1", "-s", str(a), "-e", str(b), "-a",
    ], workdir, timeout=timeout, gpu=True)
    out = workdir / "frames.zip"
    with zipfile.ZipFile(out, "w", zipfile.ZIP_STORED) as zf:
        for f in range(a, b + 1):
            path = workdir / "frames" / f"frame_{f:05d}.png"
            if not path.exists():
                raise RuntimeError(f"Blender did not produce frame {f}.")
            zf.write(path, path.name)
    return {"frames": list(range(a, b + 1)), "gpu": has_nvidia_gpu()}, {"frames": (out, "frames.zip")}


def _blender_preview(data: dict[str, Any], inputs: dict[str, Path], workdir: Path, timeout: int) -> Result:
    frames_dir = workdir / "frames"
    frames_dir.mkdir(exist_ok=True)
    for key in sorted(inputs):
        with zipfile.ZipFile(inputs[key]) as zf:
            zf.extractall(frames_dir)
    out = workdir / "preview.mp4"
    run_tool("ffmpeg", [
        "-hide_banner", "-nostdin", "-y", "-loglevel", "error",
        "-framerate", str(int(data["fps"])), "-start_number", str(int(data["frame_start"])),
        "-i", "frames/frame_%05d.png", "-c:v", "libx264", "-crf", "20", "-pix_fmt", "yuv420p",
        "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", "-movflags", "+faststart", out.name,
    ], workdir, timeout=timeout)
    return {"size_bytes": out.stat().st_size}, {"preview": (out, "preview.mp4")}


# ------------------------------------------------------------------ transcription
_whisper_models: dict[str, Any] = {}


def transcribe(data: dict[str, Any], inputs: dict[str, Path], workdir: Path, timeout: int) -> Result:
    from faster_whisper import WhisperModel

    src = _local(inputs["source"], workdir, "source" + inputs["source"].suffix)
    wav = workdir / "segment.wav"
    start, length = float(data["start"]), float(data["duration"])
    run_tool("ffmpeg", ["-hide_banner", "-nostdin", "-y", "-loglevel", "error", "-ss", f"{start:.3f}", "-i", src.name,
                        "-t", f"{length:.3f}", "-vn", "-ac", "1", "-ar", "16000", wav.name], workdir, timeout=timeout)
    name = str(data.get("model", "base"))
    if name not in _whisper_models:
        gpu = has_nvidia_gpu()
        _whisper_models[name] = WhisperModel(name, device="cuda" if gpu else "cpu", compute_type="float16" if gpu else "int8")
    model = _whisper_models[name]
    lang = None if data.get("language") in (None, "", "auto") else data["language"]
    segments, info = model.transcribe(str(wav), language=lang, beam_size=5, vad_filter=True)
    out = [{"start": round(start + s.start, 2), "end": round(start + s.end, 2), "text": s.text.strip()} for s in segments]
    return {"segments": out, "language": info.language}, {}


# ------------------------------------------------------------------ machine learning
def ml(data: dict[str, Any], inputs: dict[str, Path], workdir: Path, timeout: int) -> Result:
    import ml_core

    if data["op"] == "train":
        train, meta = ml_core.load_dataset(inputs["train"])
        cfg = data["config"]
        params = ml_core.init_params(meta["n_in"], int(cfg["hidden"]), meta["n_out"], int(data["seed"]))
        params, history = ml_core.train(params, train, meta["task"], lr=float(cfg["lr"]), batch_size=int(data["batch_size"]),
                                        seed=int(data["seed"]), epochs=int(data["epochs"]))
        loss = ml_core.evaluate(params, train, meta)["loss"]
        path = workdir / "model.npz"
        ml_core.save_params(path, params)
        return {"final_train_loss": loss, "history": history, "epochs": int(data["epochs"])}, {"model": (path, "model.npz")}

    if data["op"] == "local_train":
        shard, meta = ml_core.load_dataset(inputs["shard"])
        start = ml_core.load_params(inputs["weights"])
        params = {k: v.copy() for k, v in start.items()}
        params, history = ml_core.train(params, shard, meta["task"], lr=float(data["lr"]), batch_size=int(data["batch_size"]),
                                        seed=int(data["seed"]), steps=int(data["steps"]))
        delta = {k: params[k] - start[k] for k in params}
        path = workdir / "delta.npz"
        ml_core.save_params(path, delta)
        loss = ml_core.evaluate(params, shard, meta)["loss"]
        return {"final_loss": loss, "history": history[-20:], "steps": int(data["steps"])}, {"delta": (path, "delta.npz")}

    raise ValueError(f"Unknown ML step {data['op']!r}")


RUNNERS: dict[str, Callable[[dict[str, Any], dict[str, Path], Path, int], Result]] = {
    "image_batch": image_batch,
    "video_transcode": video,
    "blender_render": blender,
    "audio_transcribe": transcribe,
    "ml_sweep": ml,
    "ml_distributed": ml,
}


def run(workload_type: str, data: dict[str, Any], inputs: dict[str, Path], workdir: Path, timeout: int) -> Result:
    runner = RUNNERS.get(workload_type)
    if runner is None:
        raise ValueError(f"Rejected unsupported workload: {workload_type}")
    started = time.perf_counter()
    output, uploads = runner(data, inputs, workdir, timeout)
    output["duration_ms"] = round((time.perf_counter() - started) * 1000.0, 2)
    return output, uploads
