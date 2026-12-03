"""Image batch processing: resize, convert and optimise thousands of photos.

Plan: the coordinator opens the uploaded zip, lists the images and repacks them into
one small zip per task, so each lender downloads only its share.
Verify: every output zip must contain exactly the expected files, each a valid image
within the size limit, and one random image is re-processed on the coordinator with
the same code and compared pixel by pixel.
Merge: all outputs are combined into one zip, plus preview thumbnails.
"""

import io
import random
import zipfile
from pathlib import Path
from typing import Any, Optional

from app.workloads.base import Field, FileInput, JobView, Plan, PlanError, Step, TaskSpec, VerificationError, Workload, parse_fields
from app.workloads.image_ops import FORMATS, is_image_name, output_name, process_image

MAX_IMAGES = 5000
MAX_MEMBER_BYTES = 60 * 1024 * 1024


class ImageBatch(Workload):
    id = "image_batch"
    title = "Image batch processing"
    category = "Photos & images"
    tagline = "Resize, convert and compress thousands of photos at once."
    description = (
        "Upload a zip of photos (or one image). LendR splits them across lender machines, "
        "which resize, convert and re-compress them, and returns one zip. Ideal for product "
        "catalogues, photo archives and web galleries."
    )
    icon = "image"
    unit = "image"
    unit_plural = "images"
    unit_price = 1.0
    requires = ["pillow"]
    verification = "Every file checked; one random image re-processed by LendR and compared pixel by pixel"
    outputs = "A zip of processed images and preview thumbnails"
    use_cases = ["Marketplace product photos", "Shrinking a photo archive", "Web-ready galleries"]
    file_input = FileInput(
        label="Photos (.zip) or a single image",
        accept=[".zip", ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif"],
        help="Up to 5,000 images. Folders inside the zip are kept.",
    )
    fields = [
        Field("max_size", "Longest side (px)", "int", 1920, min=64, max=8192, help="Larger images are scaled down; smaller ones are never enlarged."),
        Field("format", "Output format", "select", "jpeg", options=[
            {"value": "jpeg", "label": "JPEG"}, {"value": "webp", "label": "WebP"}, {"value": "png", "label": "PNG"},
        ]),
        Field("quality", "Quality", "int", 85, min=40, max=100, help="JPEG and WebP only."),
        Field("grayscale", "Convert to black and white", "bool", False),
        Field("images_per_task", "Images per task", "int", 25, min=1, max=200, advanced=True),
    ]

    def plan(self, params: dict[str, Any], input_path: Optional[Path], input_filename: str, workdir: Path) -> Plan:
        p = parse_fields(self.fields, params)
        if input_path is None:
            raise PlanError("Upload a zip of images or a single image.")
        op = {"max_size": p["max_size"], "format": p["format"], "quality": p["quality"], "grayscale": p["grayscale"]}

        groups: list[list[tuple[str, bytes]]] = []
        if zipfile.is_zipfile(input_path):
            with zipfile.ZipFile(input_path) as zf:
                members = [i for i in zf.infolist() if not i.is_dir() and is_image_name(i.filename)]
                if not members:
                    raise PlanError("The zip contains no supported images (JPEG, PNG, WebP, BMP, TIFF, GIF).")
                if len(members) > MAX_IMAGES:
                    raise PlanError(f"At most {MAX_IMAGES:,} images per job ({len(members):,} found).")
                names_out = set()
                for info in members:
                    if info.file_size > MAX_MEMBER_BYTES:
                        raise PlanError(f"{info.filename} is larger than 60 MB.")
                    out = output_name(info.filename, p["format"])
                    if out in names_out:
                        raise PlanError(f"Two images would produce the same output name: {out}.")
                    names_out.add(out)
                per = p["images_per_task"]
                for start in range(0, len(members), per):
                    groups.append([(i.filename, zf.read(i)) for i in members[start:start + per]])
        else:
            if not is_image_name(input_filename):
                raise PlanError("Upload a .zip of images or a single image file.")
            groups.append([(input_filename, input_path.read_bytes())])

        files: dict[str, tuple[Path, str]] = {}
        tasks: list[TaskSpec] = []
        chunks: list[list[str]] = []
        for idx, group in enumerate(groups):
            path = workdir / f"batch-{idx}.zip"
            with zipfile.ZipFile(path, "w", zipfile.ZIP_STORED) as out:
                for name, data in group:
                    out.writestr(name, data)
            files[f"batch{idx}"] = (path, f"batch-{idx}.zip")
            chunks.append([name for name, _ in group])
            tasks.append(TaskSpec(
                input={"op": op, "count": len(group), "assets": {"batch": f"file:batch{idx}"}},
                units=len(group), phase="process", requires=["pillow"], timeout=900,
            ))
        total = sum(len(c) for c in chunks)
        return Plan(
            params={**p, "images": total},
            tasks=tasks,
            files=files,
            state={"chunks": chunks},
            summary=f"{total} images in {len(tasks)} tasks",
        )

    def advance(self, view: JobView, workdir: Path) -> Step:
        p = view.params
        op = {"max_size": p["max_size"], "format": p["format"], "quality": p["quality"], "grayscale": p["grayscale"]}
        fmt_name = FORMATS[p["format"]][0]
        records = sorted(view.in_phase("process"), key=lambda r: r.index)
        chunks: list[list[str]] = view.state["chunks"]
        if len(records) != len(chunks):
            raise VerificationError("Missing task outputs.")

        from PIL import Image

        for rec, members in zip(records, chunks):
            out_path = rec.files.get("output")
            if out_path is None:
                raise VerificationError(f"Task #{rec.index + 1} returned no output.", [rec.id])
            expected = {output_name(m, p["format"]) for m in members}
            try:
                with zipfile.ZipFile(out_path) as zf:
                    names = {n for n in zf.namelist() if not n.endswith("/")}
                    if names != expected:
                        raise VerificationError(f"Task #{rec.index + 1} returned the wrong set of files.", [rec.id])
                    for name in names:
                        with Image.open(io.BytesIO(zf.read(name))) as im:
                            if im.format != fmt_name or max(im.size) > p["max_size"]:
                                raise VerificationError(f"{name} has the wrong format or size.", [rec.id])
            except zipfile.BadZipFile:
                raise VerificationError(f"Task #{rec.index + 1} returned a corrupt zip.", [rec.id])

        # Spot check: recompute one random image here and compare it with the lender's.
        rng = random.Random(view.id)
        rec_idx = rng.randrange(len(records))
        rec, members = records[rec_idx], chunks[rec_idx]
        member = rng.choice(members)
        with zipfile.ZipFile(rec.inputs["batch"]) as zf:
            original = zf.read(member)
        expected_bytes, _ = process_image(original, op)
        with zipfile.ZipFile(rec.files["output"]) as zf:
            got_bytes = zf.read(output_name(member, p["format"]))
        if _pixel_difference(expected_bytes, got_bytes) > 3.0:
            raise VerificationError(f"Spot check failed for {member}.", [rec.id])

        result_zip = workdir / "images.zip"
        previews: list[tuple[Path, str, str]] = []
        with zipfile.ZipFile(result_zip, "w", zipfile.ZIP_STORED) as out:
            for rec in records:
                with zipfile.ZipFile(rec.files["output"]) as zf:
                    for name in sorted(zf.namelist()):
                        data = zf.read(name)
                        out.writestr(name, data)
                        if len(previews) < 8:
                            thumb = workdir / f"preview-{len(previews)}.jpg"
                            with Image.open(io.BytesIO(data)) as im:
                                im = im.convert("RGB")
                                im.thumbnail((480, 480))
                                im.save(thumb, "JPEG", quality=80)
                            previews.append((thumb, f"preview-{len(previews)}-{Path(name).stem}.jpg", "preview"))
        return Step(
            result={
                "images": sum(len(c) for c in chunks),
                "format": p["format"],
                "max_size": p["max_size"],
                "spot_checked": member,
                "verified": True,
            },
            result_files=[(result_zip, "processed-images.zip", "result"), *previews],
        )


def _pixel_difference(a: bytes, b: bytes) -> float:
    import numpy as np
    from PIL import Image

    with Image.open(io.BytesIO(a)) as ia, Image.open(io.BytesIO(b)) as ib:
        if ia.size != ib.size:
            return 255.0
        xa = np.asarray(ia.convert("RGBA"), dtype=np.float32)
        xb = np.asarray(ib.convert("RGBA"), dtype=np.float32)
    return float(np.abs(xa - xb).mean())
