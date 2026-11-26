import pytest

from immich_cozyla_sync.names import norm


@pytest.mark.parametrize("a,b", [
    ("IMG_0001.HEIC", "img_0001.jpg"),
    ("PXL_20240101_000000.MP.jpg", "PXL_20240101_000000.jpg"),
    ("Photo.JPEG", "photo.jpg"),
])
def test_equivalent_names(a, b):
    assert norm(a) == norm(b)


def test_keep_case_and_distinct():
    assert norm("PXL_1.MP.jpg", keep_case=True) == "PXL_1"
    assert norm("a.jpg") != norm("b.jpg")
