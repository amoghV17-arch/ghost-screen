from core.contracts import Rect
from overlay.window import logical_rect


def test_physical_rect_rounds_outward():
    result = logical_rect(Rect(1, 2, 4, 5), 1.5)
    assert (result.x(), result.y(), result.width(), result.height()) == (0, 1, 4, 4)


def test_unscaled_rect():
    result = logical_rect(Rect(10, 20, 30, 40), 1)
    assert (result.x(), result.y(), result.width(), result.height()) == (10, 20, 30, 40)


def test_physical_screen_bounds_round_outward():
    from PySide6.QtCore import QRect
    from main import screen_bounds
    assert screen_bounds(QRect(0, 0, 101, 51), 1.25) == Rect(0, 0, 127, 64)
