import threading
import time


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
