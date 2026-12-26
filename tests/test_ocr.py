from core.contracts import Rect
from screen.ocr import Ocr, box_to_rect, parse_result


def test_box_to_rect_axis_aligned():
    box = [[10, 20], [110, 20], [110, 45], [10, 45]]
    assert box_to_rect(box) == Rect(x=10, y=20, w=100, h=25)


def test_box_to_rect_rotated_and_fractional_with_origin():
    box = [[10.2, 20.8], [50.6, 18.1], [52.1, 40.3], [9.4, 42.9]]
    rect = box_to_rect(box, origin=(100, 200))
    assert rect == Rect(x=109, y=218, w=44, h=25)


def test_parse_result_none_and_empty():
    assert parse_result(None) == []
    assert parse_result([]) == []


def test_parse_result_offsets_boxes_and_casts_score():
    raw = [
        [[[5, 6], [25, 6], [25, 16], [5, 16]], "sample", "0.95"],
    ]
    out = parse_result(raw, origin=(50, 100))
    assert out == [(Rect(x=55, y=106, w=20, h=10), "sample", 0.95)]


def test_ocr_read_delegates_to_engine_and_applies_origin():
    class FakeEngine:
        def __call__(self, img):
            assert img == "fake-img"
            return [[[[0, 0], [10, 0], [10, 8], [0, 8]], "ok", 0.88]], 12.3

    ocr = Ocr(engine=FakeEngine())
    assert ocr.read("fake-img", origin=(12, 34)) == [(Rect(x=12, y=34, w=10, h=8), "ok", 0.88)]
