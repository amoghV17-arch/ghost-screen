from core.contracts import Rect, ScanResult
from core.threat import ThreatState
from main import calculate_cover


def test_recordable_covers_entire_screen_for_every_covered_state_and_mode():
    screen = Rect(0, 0, 100, 100)
    scan = ScanResult(10, safe=(screen,))
    for state in (ThreatState.THREAT, ThreatState.RECOVERY, ThreatState.DEGRADED, ThreatState.PANIC):
        for strict in (True, False):
            assert calculate_cover(state, scan, screen, strict, True, 10) == [screen]
    assert calculate_cover(ThreatState.SAFE, scan, screen, True, True, 10) == []
