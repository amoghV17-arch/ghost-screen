import numpy as np

from core.contracts import Rect
from screen.changes import ChangeDetector, merge_rects, rects_intersect


def _solid(h=192, w=256, color=(20, 20, 20)):
    frame = np.empty((h, w, 3), dtype=np.uint8)
    frame[:] = color
    return frame


def test_first_frame_returns_full_screen():
    det = ChangeDetector()
    rects = det.detect(_solid(128, 192))
    assert rects == [Rect(0, 0, 192, 128)]


def test_identical_frame_returns_no_changes():
    det = ChangeDetector()
    f = _solid(128, 192)
    det.detect(f)
    assert det.detect(f.copy()) == []


def test_tiny_blinking_caret_is_ignored():
    det = ChangeDetector(tile_size=64, pixel_threshold=12, min_changed_ratio=0.02)
    f1 = _solid(128, 192)
    f2 = f1.copy()
    # 2x16 = 32 px change inside a 4096 px tile (< 2%)
    f2[10:26, 10:12] = (255, 255, 255)
    det.detect(f1)
    assert det.detect(f2) == []


def test_adjacent_changed_tiles_merge_into_one_rect():
    det = ChangeDetector(tile_size=64, pixel_threshold=12, min_changed_ratio=0.02)
    f1 = _solid(192, 256)
    f2 = f1.copy()
    # Change spans tile (0,0) and (0,1)
    f2[10:50, 40:90] = (255, 255, 255)
    det.detect(f1)
    assert det.detect(f2) == [Rect(0, 0, 128, 64)]


def test_separate_changed_regions_stay_separate():
    det = ChangeDetector(tile_size=64, pixel_threshold=12, min_changed_ratio=0.02)
    f1 = _solid(192, 256)
    f2 = f1.copy()
    f2[10:40, 10:40] = (255, 255, 255)
    f2[140:170, 200:230] = (255, 255, 255)
    det.detect(f1)
    rects = det.detect(f2)
    assert len(rects) == 2
    assert Rect(0, 0, 64, 64) in rects
    assert Rect(192, 128, 64, 64) in rects


def test_l_shaped_change_does_not_mark_unchanged_corner_stale():
    det = ChangeDetector()
    first = _solid(128, 128)
    changed = first.copy()
    changed[2, 2] = 255
    changed[2, 66] = 255
    changed[66, 2] = 255
    det.detect(first)
    rects = det.detect(changed)
    assert any(r.x <= 2 < r.x+r.w and r.y <= 66 < r.y+r.h for r in rects)
    assert not any(r.x <= 66 < r.x+r.w and r.y <= 66 < r.y+r.h for r in rects)


def test_changed_tile_rectangles_preserve_exact_shape_at_screen_edges():
    det = ChangeDetector(tile_size=64)
    changed = {(0, 0), (0, 1), (1, 0), (1, 2), (2, 0), (2, 2)}
    boxes = det._group_tiles(changed, 150, 150)
    for row in range(3):
        for col in range(3):
            x, y = min(col * 64 + 1, 149), min(row * 64 + 1, 149)
            covered = any(r.x <= x < r.x+r.w and r.y <= y < r.y+r.h for r in boxes)
            assert covered == ((row, col) in changed)
    assert all(r.x >= 0 and r.y >= 0 and r.x+r.w <= 150 and r.y+r.h <= 150 for r in boxes)


def test_ignore_rect_suppresses_changes():
    det = ChangeDetector(tile_size=64, pixel_threshold=12, min_changed_ratio=0.02)
    f1 = _solid(128, 128)
    f2 = f1.copy()
    f2[10:40, 10:40] = (255, 255, 255)
    det.detect(f1)
    assert det.detect(f2, ignore=[Rect(0, 0, 64, 64)]) == []


def test_reset_treats_next_frame_as_full_screen():
    det = ChangeDetector()
    f = _solid(128, 128)
    det.detect(f)
    assert det.detect(f) == []
    det.reset()
    assert det.detect(f) == [Rect(0, 0, 128, 128)]


def test_default_detects_single_pixel_and_color_only_change():
    det = ChangeDetector()
    first = np.zeros((64, 64, 3), dtype=np.uint8)
    det.detect(first)
    changed = first.copy()
    changed[5, 5] = (1, 0, 0)
    assert det.detect(changed) == [Rect(0, 0, 64, 64)]


def test_default_detects_small_caret_sized_change():
    det = ChangeDetector()
    first = _solid(64, 64)
    det.detect(first)
    changed = first.copy()
    changed[10:26, 10:12] = 255
    assert det.detect(changed) == [Rect(0, 0, 64, 64)]


def test_exact_detection_catches_each_color_channel_and_grayscale_changes():
    for channel in range(3):
        det = ChangeDetector()
        first = np.zeros((64, 64, 3), dtype=np.uint8)
        det.detect(first)
        changed = first.copy()
        changed[3, 4, channel] = 1
        assert det.detect(changed) == [Rect(0, 0, 64, 64)]
    det = ChangeDetector()
    first = np.zeros((64, 64), dtype=np.uint8)
    det.detect(first)
    changed = first.copy()
    changed[3, 4] = 1
    assert det.detect(changed) == [Rect(0, 0, 64, 64)]


def test_merge_rects_and_intersect_helpers():
    assert rects_intersect(Rect(0, 0, 10, 10), Rect(5, 5, 10, 10)) is True
    assert rects_intersect(Rect(0, 0, 10, 10), Rect(10, 0, 10, 10)) is False
    merged = merge_rects([Rect(0, 0, 64, 64), Rect(64, 0, 64, 64), Rect(200, 200, 64, 64)])
    assert merged == [Rect(0, 0, 128, 64), Rect(200, 200, 64, 64)]
