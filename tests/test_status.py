from core.contracts import Rect
from ui.status import STATE_COLORS, format_categories, to_physical_rect


def test_format_categories_empty_and_none():
    assert format_categories(None) == "none"
    assert format_categories({}) == "none"
    assert format_categories({"public": 0}) == "none"


def test_format_categories_sorts_and_limits_to_four():
    cats = {"public": 5, "email": 2, "financial": 3, "medical": 1, "api_key": 4}
    assert format_categories(cats) == "public:5, api_key:4, financial:3, email:2"


def test_to_physical_rect_rounds_outward():
    assert to_physical_rect(10, 20, 100, 50, 1.25) == Rect(x=12, y=25, w=126, h=63)
    assert to_physical_rect(10, 20, 100, 50, 1.0) == Rect(x=10, y=20, w=100, h=50)


def test_all_threat_states_have_colors():
    for state in ("SAFE", "THREAT", "RECOVERY", "DEGRADED", "PANIC", "PAUSED"):
        assert state in STATE_COLORS


def test_status_reflects_shield_caused_by_pause_or_unhealthy_workers():
    from core.threat import ThreatState
    from main import status_state
    assert status_state(ThreatState.SAFE, False, True, True) == 'SAFE'
    assert status_state(ThreatState.SAFE, True, True, True) == 'PAUSED'
    assert status_state(ThreatState.SAFE, False, False, True) == 'DEGRADED'
    assert status_state(ThreatState.SAFE, False, True, False) == 'DEGRADED'
    assert status_state(ThreatState.PANIC, True, False, False) == 'PANIC'
