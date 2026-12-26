from core.contracts import Rect, ScanResult
from core.cover import cover_rects
from core.threat import ThreatState as S

SCREEN = Rect(0, 0, 100, 100)


def covers(rects, x, y):
    return any(r.x <= x < r.x + r.w and r.y <= y < r.y + r.h for r in rects)


def test_states_and_scan_failures():
    scan = ScanResult(10, safe=(SCREEN,))
    assert cover_rects(S.SAFE, None, SCREEN, True, now=10) == []
    for state in (S.PANIC, S.DEGRADED):
        assert cover_rects(state, scan, SCREEN, True, now=10) == [SCREEN]
    for invalid in (None, ScanResult(10, ok=False), ScanResult(6), ScanResult(11)):
        assert cover_rects(S.THREAT, invalid, SCREEN, False, now=10) == [SCREEN]


def test_strict_holes_overlaps_and_stale():
    scan = ScanResult(10, safe=(Rect(10, 10, 30, 30), Rect(30, 10, 30, 30)),
                      sensitive=(Rect(20, 20, 3, 3),), stale=(Rect(35, 15, 5, 5),))
    result = cover_rects(S.RECOVERY, scan, SCREEN, True, now=10)
    assert covers(result, 0, 0)
    assert covers(result, 10, 10)
    assert not covers(result, 15, 15)
    assert not covers(result, 32, 25)
    assert covers(result, 20, 20)
    assert covers(result, 36, 16)


def test_strict_empty_small_and_out_of_bounds_holes():
    scan = ScanResult(1, safe=(Rect(0, 0, 4, 4), Rect(-30, -30, 10, 10)))
    assert cover_rects(S.THREAT, scan, SCREEN, True, now=1) == [SCREEN]


def test_relaxed_padding_clipped_and_stale():
    scan = ScanResult(1, sensitive=(Rect(0, 0, 5, 5),), stale=(Rect(80, 80, 50, 50),))
    result = cover_rects(S.THREAT, scan, SCREEN, False, now=1)
    assert result == [Rect(0, 0, 13, 13), Rect(80, 80, 20, 20)]
