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
