import threading
import time


def busy_scanner_is_shielded(worker, scan, screen, now):
    if worker is None or not worker.is_alive() or scan is None or not scan.ok:
        return False
    if not worker.is_processing(now) or not 0 <= now - scan.ts <= 60:
        return False
    return any(r.x <= screen.x and r.y <= screen.y and
               r.x + r.w >= screen.x + screen.w and
               r.y + r.h >= screen.y + screen.h for r in scan.stale)


class WorkerSupervisor:
    """Keep only current worker results and retry a dead worker once."""

    def __init__(self, factory, is_healthy, paused):
        self._factory = factory
        self._is_healthy = is_healthy
        self._paused = paused
        self._lock = threading.Lock()
        self._generation = 0
        self._latest = None
        self.worker = None
        self.restarts = 0

    def start(self):
        with self._lock:
            self._generation += 1
            generation = self._generation
            self._latest = None

        def publish(value):
            with self._lock:
                if generation == self._generation and not self._paused.is_set():
                    self._latest = value

        try:
            self.worker = self._factory(publish)
            self.worker.start()
        except Exception:
            self.worker = None

    def poll(self):
        if self.worker is None or not self.worker.is_alive():
            with self._lock:
                self._latest = None
                self._generation += 1
            if self.restarts < 1:
                self.restarts += 1
                self.start()

    def clear(self):
        with self._lock:
            self._latest = None

    def snapshot(self, now=None):
        with self._lock:
            value = self._latest
            if now is None:
                now = time.monotonic()
        ready = self.worker is not None and self.worker.is_alive() and value is not None and self._is_healthy(value, now)
        return value, ready

    def stop(self):
        if self.worker is not None:
            self.worker.stop()

    def join(self, timeout):
        if self.worker is not None:
            try:
                self.worker.join(timeout=timeout)
            except RuntimeError:
                pass
