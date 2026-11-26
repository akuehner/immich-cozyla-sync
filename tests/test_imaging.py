import io
import random

from PIL import Image

from immich_cozyla_sync.imaging import prepare


def jpeg(size, color="red", exif_orientation=None, noise=False):
    img = Image.effect_noise(size, 90).convert("RGB") if noise else Image.new("RGB", size, color)
    out = io.BytesIO()
    if exif_orientation:
        ex = Image.Exif()
        ex[0x0112] = exif_orientation
        img.save(out, "JPEG", exif=ex.tobytes())
    else:
        img.save(out, "JPEG")
    return out.getvalue()


def test_downscales_longest_edge():
    data, w, h = prepare(jpeg((4000, 3000)), max_edge=1920)
    assert (w, h) == (1920, 1440)
    assert Image.open(io.BytesIO(data)).size == (1920, 1440)


def test_small_image_not_upscaled():
    _, w, h = prepare(jpeg((800, 600)), max_edge=1920)
    assert (w, h) == (800, 600)


def test_byte_cap_enforced_on_noisy_image():
    random.seed(1)
    data, w, h = prepare(jpeg((2400, 1600), noise=True), max_edge=1920, max_bytes=300_000)
    assert len(data) <= 300_000
    assert max(w, h) <= 1920


def test_orientation_baked_into_pixels():
    # EXIF orientation 6 = rotate 90deg: a 400x200 source displays as 200x400
    data, w, h = prepare(jpeg((400, 200), exif_orientation=6))
    assert (w, h) == (200, 400)
    assert Image.open(io.BytesIO(data)).getexif().get(0x0112) in (None, 1)
