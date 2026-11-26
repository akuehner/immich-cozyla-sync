"""Frame-safe image preparation.

Output is JPEG, longest edge <= max_edge, EXIF kept (orientation baked into the pixels), and at most max_bytes:
the Cozyla upload API rejects request bodies over ~1 MiB (base64 JSON), about 780 KB of raw JPEG, so quality steps
down first and then dimensions shrink until the file fits.
"""
from __future__ import annotations

import io

from PIL import Image, ImageOps

try:  # HEIC/HEIF support is optional at import time
    from pillow_heif import register_heif_opener

    register_heif_opener()
except ImportError:  # pragma: no cover
    pass

_ORIENTATION = 0x0112


def prepare(data: bytes, max_edge: int = 1920, max_bytes: int = 740_000, quality: int = 90):
    """Return (jpeg_bytes, width, height)."""
    img = Image.open(io.BytesIO(data))
    img = ImageOps.exif_transpose(img)  # must run first: it reads the orientation tag, then strips it
    exif = img.getexif()
    exif.pop(_ORIENTATION, None)
    if img.mode != "RGB":
        img = img.convert("RGB")
    img.thumbnail((max_edge, max_edge), Image.LANCZOS)
    exif_bytes = exif.tobytes()
    qualities = [q for q in range(quality, 49, -5)] or [quality]
    while True:
        for q in qualities:
            out = io.BytesIO()
            img.save(out, "JPEG", quality=q, exif=exif_bytes)
            if out.tell() <= max_bytes:
                return out.getvalue(), img.width, img.height
        if min(img.size) < 64:
            raise ValueError("cannot fit image within max_bytes")
        img = img.resize((int(img.width * 0.9), int(img.height * 0.9)), Image.LANCZOS)
