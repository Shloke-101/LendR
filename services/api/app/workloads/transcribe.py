"""Speech-to-text transcription with Whisper (faster-whisper on the lender's machine).

Plan: the timeline is cut into segments (the browser supplies the duration).
Transcribe phase: each lender cuts its segment with FFmpeg and transcribes it,
returning timed text with timestamps shifted to the full recording.
Verify phase: one random segment is transcribed again on a machine with a different
owner; the two texts must be at least 75% similar.
Merge: plain text, SubRip subtitles (.srt) and JSON with timestamps.
"""

import difflib
import json
import math
import random
import re
from pathlib import Path
from typing import Any, Optional

from app.workloads.base import Field, FileInput, JobView, Plan, PlanError, Step, TaskSpec, VerificationError, Workload, parse_fields

SIMILARITY_THRESHOLD = 0.75
MAX_DURATION = 6 * 3600
LANGUAGES = [
    ("auto", "Detect automatically"), ("en", "English"), ("hi", "Hindi"), ("es", "Spanish"),
    ("fr", "French"), ("de", "German"), ("pt", "Portuguese"), ("ja", "Japanese"),
    ("zh", "Chinese"), ("ar", "Arabic"), ("bn", "Bengali"), ("ta", "Tamil"),
]


def _similarity(a: str, b: str) -> float:
    wa = re.sub(r"[^\w\s]", " ", a.lower()).split()
    wb = re.sub(r"[^\w\s]", " ", b.lower()).split()
    if not wa and not wb:
        return 1.0
    return difflib.SequenceMatcher(None, wa, wb, autojunk=False).ratio()


def _srt_time(seconds: float) -> str:
    ms = int(round(seconds * 1000))
    h, ms = divmod(ms, 3_600_000)
    m, ms = divmod(ms, 60_000)
    s, ms = divmod(ms, 1000)
    return f"{h:02d}:{m:02d}:{s:02d},{ms:03d}"


class AudioTranscribe(Workload):
    id = "audio_transcribe"
    title = "Speech-to-text transcription"
    category = "Audio & AI"
    tagline = "Turn lectures, interviews and podcasts into searchable text."
    description = (
        "Transcribes audio or video with the open Whisper model. Long recordings are split "
        "into segments that run on many machines at once; you get plain text, subtitles "
        "(.srt) and timestamps."
    )
    icon = "mic"
    unit = "minute"
    unit_plural = "minutes"
    unit_price = 3.0
    requires = ["ffmpeg", "whisper"]
    gpu_recommended = True
    verification = "A random segment transcribed again on another owner's machine; texts must match closely"
    outputs = "Transcript (.txt), subtitles (.srt) and timestamped JSON"
    use_cases = ["Lecture recordings into notes", "Podcast and interview transcripts", "Subtitles for videos"]
    file_input = FileInput(
        label="Audio or video file",
        accept=[".mp3", ".wav", ".m4a", ".aac", ".flac", ".ogg", ".opus", ".mp4", ".mov", ".mkv", ".webm"],
        help="Up to 6 hours. The duration is read in your browser.",
        needs_duration=True,
    )
    fields = [
        Field("language", "Language", "select", "auto", options=[{"value": v, "label": l} for v, l in LANGUAGES]),
        Field("model", "Model", "select", "base", options=[
            {"value": "tiny", "label": "Tiny (fastest)"}, {"value": "base", "label": "Base"},
            {"value": "small", "label": "Small (most accurate)"},
        ]),
        Field("segment_seconds", "Segment length (s)", "int", 300, min=60, max=1800, advanced=True),
        Field("duration_seconds", "Duration (s)", "float", 0, min=0, max=MAX_DURATION, advanced=True),
    ]

    def plan(self, params: dict[str, Any], input_path: Optional[Path], input_filename: str, workdir: Path) -> Plan:
        p = parse_fields(self.fields, params)
        if input_path is None:
            raise PlanError("Upload an audio or video file.")
        duration = float(p["duration_seconds"])
        if duration <= 0.5:
            raise PlanError("Could not read the recording's duration. Try another browser or file.")
        seg = int(p["segment_seconds"])
        count = max(1, math.ceil(duration / seg))
        tasks = []
        for i in range(count):
            start = i * seg
            length = min(seg, duration - start)
            tasks.append(TaskSpec(
                input={"op": "transcribe", "index": i, "start": round(start, 3), "duration": round(length, 3),
                       "language": p["language"], "model": p["model"], "assets": {"source": "input"}},
                units=max(1, math.ceil(length / 60)), phase="transcribe", requires=["ffmpeg", "whisper"],
                timeout=int(max(1200, length * 10)),
            ))
        return Plan(params={**p, "segments": count}, tasks=tasks,
                    future_units=[max(1, math.ceil(min(seg, duration) / 60))],
                    summary=f"{duration / 60:.1f} min of audio in {count} segments")

    def advance(self, view: JobView, workdir: Path) -> Step:
        st = dict(view.state)
        parts = sorted(view.in_phase("transcribe"), key=lambda r: r.input["index"])
        for rec in parts:
            if not isinstance(rec.output.get("segments"), list):
                raise VerificationError(f"Segment {rec.input['index'] + 1} returned no transcript.", [rec.id])

        if not st.get("verify_sent"):
            rng = random.Random(view.id)
            rec = rng.choice(parts)
            spec = TaskSpec(input={**rec.input}, units=max(1, math.ceil(rec.input["duration"] / 60)),
                            phase="verify", requires=["ffmpeg", "whisper"], timeout=int(max(1200, rec.input["duration"] * 10)),
                            exclude_user_id=rec.node_user_id)
            st.update(verify_sent=True, original_task=rec.id)
            return Step(tasks=[spec], phase="verify", state=st)

        original = next(r for r in parts if r.id == st["original_task"])
        check = view.in_phase("verify")[-1]
        sim = _similarity(_text(original.output), _text(check.output))
        if sim < SIMILARITY_THRESHOLD:
            raise VerificationError(
                f"Segment {original.input['index'] + 1} transcribed very differently on two machines ({sim:.0%} similar).",
                [original.id],
            )

        segments: list[dict[str, Any]] = []
        for rec in parts:
            for s in rec.output["segments"]:
                text = str(s.get("text", "")).strip()
                if text:
                    segments.append({"start": float(s.get("start", 0)), "end": float(s.get("end", 0)), "text": text})
        segments.sort(key=lambda s: s["start"])
        txt = workdir / "transcript.txt"
        srt = workdir / "subtitles.srt"
        js = workdir / "transcript.json"
        txt.write_text("\n".join(s["text"] for s in segments) + "\n", encoding="utf-8")
        srt.write_text(
            "".join(f"{i}\n{_srt_time(s['start'])} --> {_srt_time(s['end'])}\n{s['text']}\n\n" for i, s in enumerate(segments, 1)),
            encoding="utf-8",
        )
        languages = sorted({str(r.output.get("language", "")) for r in parts if r.output.get("language")})
        js.write_text(json.dumps({"language": languages, "segments": segments}, ensure_ascii=False, indent=1), encoding="utf-8")
        full = " ".join(s["text"] for s in segments)
        return Step(
            result={
                "words": len(full.split()),
                "segments": len(segments),
                "language": ", ".join(languages) or view.params["language"],
                "preview": full[:600],
                "verification_similarity": round(sim, 3),
                "verified": True,
            },
            result_files=[(txt, "transcript.txt", "result"), (srt, "subtitles.srt", "result"), (js, "transcript.json", "result")],
        )


def _text(output: dict[str, Any]) -> str:
    return " ".join(str(s.get("text", "")) for s in output.get("segments", []))
