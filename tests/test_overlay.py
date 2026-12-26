from core.contracts import Rect
from overlay.window import logical_rect


def test_physical_rect_rounds_outward():
    result = logical_rect(Rect(1, 2, 4, 5), 1.5)
    assert (result.x(), result.y(), result.width(), result.height()) == (0, 1, 4, 4)


def test_unscaled_rect():
    result = logical_rect(Rect(10, 20, 30, 40), 1)
    assert (result.x(), result.y(), result.width(), result.height()) == (10, 20, 30, 40)
