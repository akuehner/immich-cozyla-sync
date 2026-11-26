"""Filename normalisation used for duplicate detection."""
from pathlib import Path


def norm(filename: str, keep_case: bool = False) -> str:
    """Stem without the Pixel motion-photo '.MP' marker, lower-cased unless keep_case.

    The frame stores every upload as .jpg, so 'IMG.HEIC', 'img.jpg' and 'PXL_1.MP.jpg' vs 'PXL_1.jpg' must compare equal.
    """
    stem = Path(filename).stem
    if stem.lower().endswith(".mp"):
        stem = stem[:-3]
    return stem if keep_case else stem.lower()
