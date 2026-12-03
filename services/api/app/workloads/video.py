"""Distributed video encoding with FFmpeg.

Plan: the browser reads the video's duration; the coordinator cuts the timeline into
segments (no file processing on the coordinator).
Encode phase: each lender seeks to its segment, encodes it with identical settings
(fixed keyframe interval so segments join cleanly) and uploads it with its measured
duration and the source's duration.
Merge phase: one lender joins the segments without re-encoding and adds the audio
track from the source in a single pass (no clicks at segment joins).
Verify: every segment's duration must match its slot, the source must be as long as
declared, and the joined file must be as long as the source.
"""

import math
from pathlib import Path
from typing import Any, Optional

from app.workloads.base import Field, FileInput, JobView, Plan, PlanError, Step, TaskSpec, VerificationError, Workload, parse_fields

CRF = {
    "h264": {"high": 18, "balanced": 23, "small": 28},
    "h265": {"high": 22, "balanced": 28, "small": 32},
}
MAX_DURATION = 4 * 3600


def _tolerance(seconds: float) -> float:
    return max(1.0, 0.03 * seconds)


class VideoTranscode(Workload):
    id = "video_transcode"
    title = "Video encoding"
    category = "Video & 3D"
    tagline = "Export and compress long videos in minutes, not hours."
    description = (
        "Converts a video to H.264 or H.265 at the resolution you choose. The video is cut "
        "into segments that many machines encode at the same time, then joined back together "
        "with the original audio. Great for vlogs, recordings, and shrinking a video library."
    )
    icon = "film"
    unit = "minute"
    unit_plural = "minutes"
    unit_price = 4.0
    requires = ["ffmpeg"]
    verification = "Every segment's length checked against its slot; the joined video must match the source"
    outputs = "One MP4 file and a poster image"
    use_cases = ["Exporting a vlog or wedding video", "Shrinking phone videos with H.265", "Converting 4K to 1080p"]
    file_input = FileInput(
        label="Video file",
        accept=[".mp4", ".mov", ".mkv", ".webm", ".avi", ".m4v"],
        help="Up to 4 hours. The duration is read in your browser.",
        needs_duration=True,
    )
    fields = [
        Field("codec", "Codec", "select", "h264", options=[
            {"value": "h264", "label": "H.264 (plays everywhere)"},
            {"value": "h265", "label": "H.265 (about half the size)"},
        ]),
        Field("resolution", "Resolution", "select", "1080", options=[
            {"value": "source", "label": "Same as source"}, {"value": "2160", "label": "4K (2160p)"},
            {"value": "1440", "label": "1440p"}, {"value": "1080", "label": "1080p"},
            {"value": "720", "label": "720p"}, {"value": "480", "label": "480p"},
        ]),
        Field("quality", "Quality", "select", "balanced", options=[
            {"value": "high", "label": "High"}, {"value": "balanced", "label": "Balanced"},
            {"value": "small", "label": "Smallest file"},
        ]),
        Field("segment_seconds", "Segment length (s)", "int", 60, min=10, max=600, advanced=True),
        Field("duration_seconds", "Duration (s)", "float", 0, min=0, max=MAX_DURATION, advanced=True),
    ]

    def plan(self, params: dict[str, Any], input_path: Optional[Path], input_filename: str, workdir: Path) -> Plan:
        p = parse_fields(self.fields, params)
        if input_path is None:
            raise PlanError("Upload a video file.")
        duration = float(p["duration_seconds"])
        if duration <= 0.5:
            raise PlanError("Could not read the video's duration. Try another browser or file.")
        seg = int(p["segment_seconds"])
        count = max(1, math.ceil(duration / seg))
        height = 0 if p["resolution"] == "source" else int(p["resolution"])
        crf = CRF[p["codec"]][p["quality"]]
        tasks = []
        for i in range(count):
            start = i * seg
            length = min(seg, duration - start)
            tasks.append(TaskSpec(
                input={
                    "op": "encode", "index": i, "start": round(start, 3), "duration": round(length, 3),
                    "codec": p["codec"], "height": height, "crf": crf, "assets": {"source": "input"},
                },
                units=max(1, math.ceil(length / 60)), phase="encode", requires=["ffmpeg"],
                timeout=int(max(900, length * 30)),
            ))
        stem = Path(input_filename).stem or "video"
        suffix = "source" if height == 0 else f"{height}p"
        return Plan(
            params={**p, "segments": count, "output_name": f"{stem}-{p['codec']}-{suffix}.mp4"},
            tasks=tasks,
            future_units=[max(1, math.ceil(duration / 600))],
            summary=f"{duration / 60:.1f} min of video in {count} segments",
        )

    def advance(self, view: JobView, workdir: Path) -> Step:
        p = view.params
        duration = float(p["duration_seconds"])
        if not view.state.get("encoded"):
            records = sorted(view.in_phase("encode"), key=lambda r: r.input["index"])
            for rec in records:
                if "segment" not in rec.file_ids:
                    raise VerificationError(f"Segment {rec.input['index'] + 1} has no output file.", [rec.id])
                got = float(rec.output.get("duration") or 0)
                want = float(rec.input["duration"])
                if abs(got - want) > _tolerance(want):
                    raise VerificationError(
                        f"Segment {rec.input['index'] + 1} is {got:.1f}s long, expected {want:.1f}s.", [rec.id]
                    )
            sources = [float(r.output.get("source_duration") or 0) for r in records]
            measured = max(sources) if sources else 0
            if measured and measured + _tolerance(duration) < duration:
                raise VerificationError(
                    f"The video is {measured:.1f}s long, shorter than the declared {duration:.1f}s."
                )
            assets = {"source": "input"}
            for rec in records:
                assets[f"seg{rec.input['index']:04d}"] = f"asset:{rec.file_ids['segment']}"
            merge = TaskSpec(
                input={"op": "merge", "count": len(records), "output_name": p["output_name"], "assets": assets},
                units=max(1, math.ceil(duration / 600)), phase="merge", requires=["ffmpeg"],
                timeout=int(max(1800, duration * 2)),
            )
            return Step(tasks=[merge], phase="merge", state={**view.state, "encoded": True})

        merged = view.in_phase("merge")
        if not merged:
            raise VerificationError("The merge step produced no output.")
        rec = merged[-1]
        if "video" not in rec.file_ids:
            raise VerificationError("The merge step returned no video.", [rec.id])
        got = float(rec.output.get("duration") or 0)
        if abs(got - duration) > max(2.0, 0.02 * duration):
            raise VerificationError(f"The joined video is {got:.1f}s long, expected {duration:.1f}s.", [rec.id])
        promote = [(rec.file_ids["video"], "result")]
        if "poster" in rec.file_ids:
            promote.append((rec.file_ids["poster"], "preview"))
        return Step(
            result={
                "duration_seconds": round(got, 2),
                "codec": p["codec"],
                "resolution": p["resolution"],
                "segments": p["segments"],
                "size_bytes": rec.output.get("size_bytes"),
                "verified": True,
            },
            result_asset_ids=promote,
        )
