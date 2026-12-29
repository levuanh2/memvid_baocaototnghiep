import pytest

from app.graphs.derivative_support import supported


@pytest.mark.parametrize("source, answer, expected", [
    ("Đa thức x² có đạo hàm 2x.", "Đạo hàm x² là 2x.", True),
    ("Hàm số liên tục.", "Đạo hàm x² là 2x.", False),
    ("Đa thức x² có đạo hàm 2x.", "Đạo hàm x² là 2x. Đạo hàm sin(x) là cos(x).", False),
    ("Đạo hàm x² không phải là x.", "Đạo hàm x² là x.", False),
    ("Đa thức x² có đạo hàm 2x.", "Đạo hàm 2x là x².", False),
    ("", "Đạo hàm x² là 2x.", False),
])
def test_derivative_support(source, answer, expected):
    assert supported(answer, [source] if source else []) is expected
