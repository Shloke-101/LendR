"""Distributed Blender rendering, split by frame.

Render phase: each task renders a range of frames (Cycles with a fixed seed) and
uploads them as a zip. Lenders run Blender with scripts in the scene disabled, in the
LendR runner container when Docker is available.
Verify phase: one random frame is rendered again on a machine with a different owner
and compared with the original. On a mismatch a third machine breaks the tie: the
machine that disagrees is penalised and, if it was the original, the job fails and
is refunded.
Preview phase (optional): one machine encodes the frames into an MP4 preview.
Merge: frames are combined into one zip with preview thumbnails.
"""

import io
import random
import zipfile
from pathlib import Path
from typing import Any, Optional

from app.workloads.base import Field, FileInput, JobView, Plan, PlanError, Step, TaskSpec, TaskRecord, VerificationError, Workload, parse_fields

MAX_FRAMES = 2000
MATCH_THRESHOLD = 0.03  # mean absolute pixel difference, as a fraction of full scale


def frame_name(frame: int) -> str:
    return f"frame_{frame:05d}.png"


class BlenderRender(Workload):
    id = "blender_render"
    title = "3D rendering (Blender)"
    category = "Video & 3D"
    tagline = "Render animations on many GPUs at once."
    description = (
        "Upload a packed .blend file and choose the frames. Each machine renders a range of "
        "frames; one frame is rendered twice on different owners' machines to verify the "
        "result. You get every frame as PNG and an optional MP4 preview."
    )
    icon = "box"
    unit = "frame"
    unit_plural = "frames"
    unit_price = 5.0
    requires = ["blender"]
    gpu_recommended = True
    verification = "A random frame re-rendered on another owner's machine and compared; a third machine breaks ties"
    outputs = "All frames as PNG in a zip, preview thumbnails and an optional MP4 preview"
    use_cases = ["Animation and motion graphics", "Product turntables", "Architectural walkthroughs"]
    file_input = FileInput(
        label="Blender file (.blend)",
        accept=[".blend"],
        help="Pack external files first: File > External Data > Pack Resources.",
    )
    fields = [
        Field("frame_start", "First frame", "int", 1, min=0, max=100_000),
        Field("frame_end", "Last frame", "int", 48, min=0, max=100_000),
        Field("engine", "Render engine", "select", "CYCLES", options=[
            {"value": "CYCLES", "label": "Cycles"},
            {"value": "BLENDER_EEVEE_NEXT", "label": "Eevee"},
            {"value": "BLENDER_WORKBENCH", "label": "Workbench"},
        ]),
        Field("samples", "Samples (0 = scene setting)", "int", 0, min=0, max=8192),
        Field("resolution_percent", "Resolution scale (%)", "int", 100, min=10, max=100),
        Field("make_preview", "Also make an MP4 preview", "bool", True),
        Field("fps", "Preview frame rate", "int", 24, min=1, max=120, advanced=True),
        Field("frames_per_task", "Frames per task", "int", 4, min=1, max=50, advanced=True),
    ]

    def plan(self, params: dict[str, Any], input_path: Optional[Path], input_filename: str, workdir: Path) -> Plan:
        p = parse_fields(self.fields, params)
        if input_path is None or not input_filename.lower().endswith(".blend"):
            raise PlanError("Upload a .blend file.")
        with open(input_path, "rb") as fh:
            head = fh.read(7)
        if head not in (b"BLENDER",) and not head.startswith(b"\x1f\x8b") and not head.startswith(b"\x28\xb5\x2f\xfd"):
            raise PlanError("This does not look like a Blender file.")
        start, end = p["frame_start"], p["frame_end"]
        if end < start:
            raise PlanError("Last frame must be after the first frame.")
        if end - start + 1 > MAX_FRAMES:
            raise PlanError(f"At most {MAX_FRAMES:,} frames per job.")
        render = {"engine": p["engine"], "samples": p["samples"], "resolution_percent": p["resolution_percent"]}
        tasks = []
        per = p["frames_per_task"]
        for idx, a in enumerate(range(start, end + 1, per)):
            b = min(end, a + per - 1)
            tasks.append(TaskSpec(
                input={"op": "render", "chunk": idx, "frame_start": a, "frame_end": b, "render": render, "assets": {"scene": "input"}},
                units=b - a + 1, phase="render", requires=["blender"], timeout=4 * 3600,
            ))
        future = [1, 1] + ([1] if p["make_preview"] else [])
        frames = end - start + 1
        return Plan(params={**p, "frames": frames}, tasks=tasks, future_units=future,
                    summary=f"{frames} frames in {len(tasks)} tasks")

    # ------------------------------------------------------------------ advance
    def advance(self, view: JobView, workdir: Path) -> Step:
        p, st = view.params, dict(view.state)
        renders = sorted(view.in_phase("render"), key=lambda r: r.input["chunk"])

        if not st.get("checked"):
            for rec in renders:
                self._check_chunk(rec)
            rng = random.Random(view.id)
            rec = rng.choice(renders)
            frame = rng.randint(rec.input["frame_start"], rec.input["frame_end"])
            spec = self._single_frame_task(view, frame, "verify", exclude=rec.node_user_id)
            st.update(checked=True, verify_frame=frame, original_task=rec.id)
            return Step(tasks=[spec], phase="verify", state=st)

        frame = st["verify_frame"]
        original = next(r for r in renders if r.id == st["original_task"])
        if not st.get("verified"):
            verify = view.in_phase("verify")[-1]
            diff = _frame_difference(_frame_bytes(original, frame), _frame_bytes(verify, frame))
            if diff <= MATCH_THRESHOLD:
                st.update(verified=True, difference=round(diff, 4))
            elif not st.get("tiebreak_sent"):
                spec = self._single_frame_task(view, frame, "tiebreak", exclude=None)
                spec.input["exclude_users"] = [original.node_user_id, verify.node_user_id]
                st.update(tiebreak_sent=True, verify_difference=round(diff, 4))
                return Step(tasks=[spec], phase="tiebreak", state=st)
            else:
                tie = view.in_phase("tiebreak")[-1]
                tie_vs_orig = _frame_difference(_frame_bytes(tie, frame), _frame_bytes(original, frame))
                tie_vs_verify = _frame_difference(_frame_bytes(tie, frame), _frame_bytes(verify, frame))
                if tie_vs_orig <= MATCH_THRESHOLD:
                    st.update(verified=True, difference=round(tie_vs_orig, 4), rejected_verifier=verify.id)
                    step_unpaid = [verify.id]
                    return self._after_verify(view, workdir, st, renders, unpaid=step_unpaid)
                if tie_vs_verify <= MATCH_THRESHOLD:
                    raise VerificationError(
                        f"Frame {frame} rendered by the original machine did not match two other machines.",
                        [original.id],
                    )
                raise VerificationError(
                    f"Frame {frame} rendered differently on three machines; the scene may not render deterministically."
                )
        return self._after_verify(view, workdir, st, renders)

    def _after_verify(self, view: JobView, workdir: Path, st: dict[str, Any], renders: list[TaskRecord], unpaid: Optional[list[str]] = None) -> Step:
        p = view.params
        if p["make_preview"] and not st.get("preview_sent"):
            assets = {f"frames{r.input['chunk']:04d}": f"asset:{r.file_ids['frames']}" for r in renders}
            spec = TaskSpec(
                input={"op": "preview", "fps": p["fps"], "frame_start": p["frame_start"], "assets": assets},
                units=1, phase="preview", requires=["ffmpeg"], timeout=3600,
            )
            st["preview_sent"] = True
            return Step(tasks=[spec], phase="preview", state=st, unpaid_task_ids=unpaid or [])

        frames_zip = workdir / "frames.zip"
        names: list[str] = []
        with zipfile.ZipFile(frames_zip, "w", zipfile.ZIP_STORED) as out:
            for rec in renders:
                with zipfile.ZipFile(rec.files["frames"]) as zf:
                    for name in sorted(zf.namelist()):
                        out.writestr(name, zf.read(name))
                        names.append(name)
        previews = _thumbnails(frames_zip, [names[0], names[len(names) // 2], names[-1]], workdir)
        promote: list[tuple[str, str]] = []
        for rec in view.in_phase("preview")[-1:]:
            if "preview" in rec.file_ids:
                promote.append((rec.file_ids["preview"], "result"))
        return Step(
            result={
                "frames": len(names),
                "verified_frame": st["verify_frame"],
                "frame_difference": st.get("difference"),
                "verified": True,
            },
            result_files=[(frames_zip, "frames.zip", "result"), *previews],
            result_asset_ids=promote,
            unpaid_task_ids=unpaid or [],
        )

    def _single_frame_task(self, view: JobView, frame: int, phase: str, exclude: Optional[str]) -> TaskSpec:
        p = view.params
        render = {"engine": p["engine"], "samples": p["samples"], "resolution_percent": p["resolution_percent"]}
        return TaskSpec(
            input={"op": "render", "chunk": -1, "frame_start": frame, "frame_end": frame, "render": render, "assets": {"scene": "input"}},
            units=1, phase=phase, requires=["blender"], timeout=4 * 3600, exclude_user_id=exclude,
        )

    @staticmethod
    def _check_chunk(rec: TaskRecord) -> None:
        from PIL import Image

        path = rec.files.get("frames")
        if path is None:
            raise VerificationError(f"Task #{rec.index + 1} returned no frames.", [rec.id])
        expected = {frame_name(f) for f in range(rec.input["frame_start"], rec.input["frame_end"] + 1)}
        try:
            with zipfile.ZipFile(path) as zf:
                if set(zf.namelist()) != expected:
                    raise VerificationError(f"Task #{rec.index + 1} returned the wrong frames.", [rec.id])
                sizes = set()
                for name in expected:
                    with Image.open(io.BytesIO(zf.read(name))) as im:
                        if im.format != "PNG":
                            raise VerificationError(f"{name} is not a PNG.", [rec.id])
                        sizes.add(im.size)
                if len(sizes) != 1:
                    raise VerificationError(f"Task #{rec.index + 1} returned frames of different sizes.", [rec.id])
        except zipfile.BadZipFile:
            raise VerificationError(f"Task #{rec.index + 1} returned a corrupt zip.", [rec.id])


def _frame_bytes(rec: TaskRecord, frame: int) -> bytes:
    path = rec.files.get("frames")
    if path is None:
        raise VerificationError("A verification render returned no frame.", [rec.id])
    try:
        with zipfile.ZipFile(path) as zf:
            return zf.read(frame_name(frame))
    except (KeyError, zipfile.BadZipFile):
        raise VerificationError(f"Frame {frame} is missing from a render.", [rec.id])


def _frame_difference(a: bytes, b: bytes) -> float:
    import numpy as np
    from PIL import Image

    with Image.open(io.BytesIO(a)) as ia, Image.open(io.BytesIO(b)) as ib:
        if ia.size != ib.size:
            return 1.0
        xa = np.asarray(ia.convert("RGB"), dtype=np.float32)
        xb = np.asarray(ib.convert("RGB"), dtype=np.float32)
    return float(np.abs(xa - xb).mean() / 255.0)


def _thumbnails(frames_zip: Path, names: list[str], workdir: Path) -> list[tuple[Path, str, str]]:
    from PIL import Image

    out = []
    seen = set()
    with zipfile.ZipFile(frames_zip) as zf:
        for name in names:
            if name in seen:
                continue
            seen.add(name)
            path = workdir / f"thumb-{len(out)}.jpg"
            with Image.open(io.BytesIO(zf.read(name))) as im:
                im = im.convert("RGB")
                im.thumbnail((640, 640))
                im.save(path, "JPEG", quality=85)
            out.append((path, f"{Path(name).stem}.jpg", "preview"))
    return out
