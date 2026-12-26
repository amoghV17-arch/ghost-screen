from core.contracts import Rect, ScanResult
from core.threat import ThreatState
from main import Hotkeys, calculate_cover, guarded_cover


def test_recordable_covers_entire_screen_for_every_covered_state_and_mode():
    screen = Rect(0, 0, 100, 100)
    scan = ScanResult(10, safe=(screen,))
    for state in (ThreatState.THREAT, ThreatState.RECOVERY, ThreatState.DEGRADED, ThreatState.PANIC):
        for strict in (True, False):
            assert calculate_cover(state, scan, screen, strict, True, 10) == [screen]
    assert calculate_cover(ThreatState.SAFE, scan, screen, True, True, 10) == []


def test_monitoring_pause_and_unhealthy_workers_always_cover():
    screen = Rect(0, 0, 100, 100)
    scan = ScanResult(10, safe=(screen,))
    for paused, camera_ready, scanner_ready in ((True, True, True), (False, False, True), (False, True, False)):
        for strict in (True, False):
            assert guarded_cover(ThreatState.SAFE, scan, screen, strict, False, 10,
                                 paused, camera_ready, scanner_ready) == [screen]


def test_hotkey_signals_dispatch_to_requested_actions():
    from core.threat import ThreatMachine
    calls = []
    machine = ThreatMachine()
    hotkeys = Hotkeys(machine, lambda: calls.append('mode'), lambda: calls.append('pause'))
    hotkeys.mode.emit()
    hotkeys.pause.emit()
    hotkeys.panic.emit()
    assert calls == ['mode', 'pause']
    assert machine.state == ThreatState.PANIC


def test_busy_scan_does_not_cover_safe_state_but_keeps_threat_fully_covered():
    from core.workers import busy_scanner_is_shielded
    class Worker:
        def is_alive(self): return True
        def is_processing(self, now): return now < 60
    screen = Rect(0, 0, 100, 100)
    scan = ScanResult(1, stale=(screen,))
    ready = busy_scanner_is_shielded(Worker(), scan, screen, 10)
    assert ready
    assert guarded_cover(ThreatState.SAFE, scan, screen, False, False, 10, False, True, ready) == []
    assert guarded_cover(ThreatState.THREAT, scan, screen, False, False, 10, False, True, ready) == [screen]
