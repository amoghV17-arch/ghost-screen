from core.contracts import FaceState
from core.threat import ThreatMachine, ThreatState as S


def face(t, count=1, healthy=True):
    return FaceState(t, count, healthy)


def test_confirmation_requires_three_distinct_consecutive_frames():
    m = ThreatMachine()
    assert m.update(face(0, 2), 0) == S.SAFE
    assert m.update(face(0, 2), .01) == S.SAFE
    assert m.update(face(.1, 2), .1) == S.SAFE
    assert m.update(face(.2, 1), .2) == S.SAFE
    assert m.update(face(.3, 2), .3) == S.SAFE
    assert m.update(face(.4, 2), .4) == S.SAFE
    assert m.update(face(.5, 2), .5) == S.THREAT


def test_recovery_and_returning_face():
    m = ThreatMachine()
    for t in (0, .1, .2):
        m.update(face(t, 2), t)
    assert m.update(face(.3), .3) == S.RECOVERY
    assert m.update(face(.4, 2), .4) == S.THREAT
    assert m.update(face(.5), .5) == S.RECOVERY
    assert m.update(face(1.4), 1.4) == S.RECOVERY
    assert m.update(face(2.0), 2.0) == S.SAFE


def test_stale_and_unhealthy_fail_closed_and_recover():
    m = ThreatMachine()
    assert m.update(None, 0) == S.SAFE
    assert m.update(None, 1) == S.DEGRADED
    assert m.update(face(1.1), 1.1) == S.RECOVERY
    assert m.update(face(2.0), 2.0) == S.RECOVERY
    assert m.update(face(2.6), 2.6) == S.SAFE
    assert m.update(face(2.7, healthy=False), 2.7) == S.SAFE
    assert m.update(face(3.3, healthy=False), 3.3) == S.SAFE
    assert m.update(face(3.8, healthy=False), 3.8) == S.DEGRADED
    assert m.update(face(3.9, 2), 3.9) == S.THREAT
    assert m.update(face(3.9, 2), 4.9) == S.DEGRADED


def test_panic_remains_covered_until_released_and_health_rechecked():
    m = ThreatMachine()
    assert m.toggle_panic() == S.PANIC
    assert m.update(face(0), 0) == S.PANIC
    assert m.update(None, 2) == S.PANIC
    assert m.toggle_panic() == S.DEGRADED
    assert m.update(face(2.1), 2.1) == S.RECOVERY
