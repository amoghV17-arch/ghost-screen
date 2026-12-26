import threading

from core.contracts import FaceState
from core.workers import WorkerSupervisor


class FakeWorker:
    def __init__(self, callback):
        self.callback = callback
        self.alive = False
    def start(self):
        self.alive = True
    def is_alive(self):
        return self.alive
    def stop(self):
        self.alive = False
    def join(self, timeout=None):
        pass


def test_dead_worker_restarts_once_and_requires_fresh_healthy_data():
    paused = threading.Event()
    supervisor = WorkerSupervisor(FakeWorker, lambda f, now: f.healthy and now - f.ts < 1, paused)
    supervisor.start()
    original = supervisor.worker
    assert not supervisor.snapshot(1)[1]
    original.callback(FaceState(1, 1, True))
    assert supervisor.snapshot(1)[1]
    original.alive = False
    supervisor.poll()
    assert supervisor.restarts == 1
    assert supervisor.worker is not original
    original.callback(FaceState(2, 1, True))
    assert not supervisor.snapshot(2)[1]
    supervisor.worker.callback(FaceState(2, 0, False))
    assert not supervisor.snapshot(2)[1]
    supervisor.worker.callback(FaceState(2.1, 1, True))
    assert supervisor.snapshot(2.1)[1]
    supervisor.worker.alive = False
    supervisor.poll()
    assert supervisor.restarts == 1
    assert not supervisor.snapshot(3)[1]


def test_paused_updates_are_discarded_and_stale_results_are_not_ready():
    paused = threading.Event()
    supervisor = WorkerSupervisor(FakeWorker, lambda f, now: f.healthy and now - f.ts < 1, paused)
    supervisor.start()
    paused.set()
    supervisor.worker.callback(FaceState(1, 1, True))
    paused.clear()
    assert not supervisor.snapshot(1)[1]
    supervisor.worker.callback(FaceState(1, 1, True))
    assert not supervisor.snapshot(2)[1]
    supervisor.clear()
    assert not supervisor.snapshot(1)[1]


def test_worker_start_failure_retries_once_and_stays_unready():
    attempts = []
    def fail(_callback):
        attempts.append(1)
        raise RuntimeError('failed to start')
    supervisor = WorkerSupervisor(fail, lambda value, now: True, threading.Event())
    supervisor.start()
    supervisor.poll()
    supervisor.poll()
    assert len(attempts) == 2
    assert not supervisor.snapshot(0)[1]


def test_busy_scanner_is_healthy_only_with_a_recent_full_shield():
    from core.contracts import Rect, ScanResult
    from core.workers import busy_scanner_is_shielded
    screen = Rect(0, 0, 100, 100)
    class Scanner:
        def __init__(self, active=True): self.active = active
        def is_alive(self): return self.active
        def is_processing(self, now): return self.active and now < 60
    scan = ScanResult(0, stale=(screen,))
    assert busy_scanner_is_shielded(Scanner(), scan, screen, 10)
    assert not busy_scanner_is_shielded(Scanner(), ScanResult(0, stale=(Rect(0, 0, 50, 50),)), screen, 10)
    assert not busy_scanner_is_shielded(Scanner(), ScanResult(0, ok=False), screen, 10)
    assert not busy_scanner_is_shielded(Scanner(False), scan, screen, 10)
    assert not busy_scanner_is_shielded(Scanner(), scan, screen, 60)


def test_live_snapshot_uses_time_after_reading_result(monkeypatch):
    import core.workers as workers
    paused = threading.Event()
    supervisor = WorkerSupervisor(FakeWorker, lambda f, now: 0 <= now - f.ts < 1, paused)
    supervisor.start()
    supervisor.worker.callback(FaceState(10, 1, True))
    monkeypatch.setattr(workers.time, 'monotonic', lambda: 10.01)
    value, ready = supervisor.snapshot()
    assert value.ts == 10 and ready
