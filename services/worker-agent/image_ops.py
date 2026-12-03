"""Image batch operation shared by the coordinator (spot checks) and the worker.

Keep this file identical in services/api/app/workloads/image_ops.py and
services/worker-agent/image_ops.py: the coordinator re-runs one image with this
exact code to verify a lender's output.
"""

import io
import posixpath
from typing import Any

SUPPORTED_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif"}
FORMATS = {"jpeg": ("JPEG", ".jpg"), "png": ("PNG", ".png"), "webp": ("WEBP", ".webp")}
MAX_PIXELS = 80_000_000


def is_image_name(name: str) -> bool:
    base = posixpath.basename(name)
    if not base or base.startswith(".") or name.startswith("__MACOSX/") or name.endswith("/"):
        return False
    return posixpath.splitext(base)[1].lower() in SUPPORTED_EXTENSIONS


def output_name(member: str, fmt: str) -> str:
    stem = posixpath.splitext(member.replace("\\", "/").lstrip("/"))[0]
    parts = [p for p in stem.split("/") if p not in ("", ".", "..")]
    return "/".join(parts or ["image"]) + FORMATS[fmt][1]


def process_image(data: bytes, op: dict[str, Any]) -> tuple[bytes, tuple[int, int]]:
    """Resize (never enlarge), optionally greyscale, and re-encode one image."""
    from PIL import Image, ImageOps

    Image.MAX_IMAGE_PIXELS = MAX_PIXELS
    fmt_name, _ = FORMATS[op["format"]]
    max_size = int(op["max_size"])
    with Image.open(io.BytesIO(data)) as src:
        src.seek(0)
        im = ImageOps.exif_transpose(src)
        im.load()
    if op.get("grayscale"):
        im = im.convert("L")
    if fmt_name == "JPEG":
        if im.mode not in ("RGB", "L"):
            im = im.convert("RGBA").convert("RGB") if im.mode in ("P", "LA", "RGBA") else im.convert("RGB")
    elif im.mode not in ("RGB", "RGBA", "L", "LA"):
        im = im.convert("RGBA")
    if max(im.size) > max_size:
        im.thumbnail((max_size, max_size), Image.Resampling.LANCZOS)
    out = io.BytesIO()
    kwargs: dict[str, Any] = {}
    if fmt_name in ("JPEG", "WEBP"):
        kwargs["quality"] = int(op.get("quality", 85))
    im.save(out, fmt_name, **kwargs)
    return out.getvalue(), im.size
