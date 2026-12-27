import threading
import time

import numpy as np

from core.contracts import Rect
from core.cover import cover_rects
from core.threat import ThreatState
from screen.scanner import Scanner


def wait_for(predicate, timeout=4):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return True
        time.sleep(.01)
    return False


class MutableCapture:
    def __init__(self):
        self.lock = threading.Lock()
        self.frame = np.zeros((192, 192, 3), dtype=np.uint8)
    def grab(self):
        with self.lock:
            return self.frame.copy()
    def change(self, x, y):
        with self.lock:
            self.frame[y:y+20, x:x+20] = 255
    def close(self):
        pass


def test_monitor_continues_and_preserves_sensitive_cover_during_ocr():
    capture = MutableCapture()
    entered, release = threading.Event(), threading.Event()
    results = []
    class Ocr:
        calls = 0
        def read(self, image, origin=(0, 0)):
            self.calls += 1
            if self.calls == 1:
                return [(Rect(5, 5, 20, 10), 'fake', .99)]
            entered.set()
            assert release.wait(8)
            return []
    scanner = Scanner(results.append, capture=capture, ocr=Ocr(),
                      classify=lambda lines: [(r, 'sensitive', 'test') for r, _, _ in lines],
                      get_foreground=lambda: 1, poll_interval=.02, settle_s=.02)
    scanner.start()
    try:
        assert wait_for(lambda: any(r.sensitive and not r.stale for r in results))
        capture.change(80, 80)
        assert entered.wait(4)
        capture.change(150, 150)
        assert wait_for(lambda: any(any(x.x <= 150 < x.x + x.w and x.y <= 150 < x.y + x.h
                                        for x in r.stale) for r in results))
        scan = results[-1]
        assert Rect(5, 5, 20, 10) in scan.sensitive
        assert Rect(0, 0, 192, 192) not in scan.stale
        covers = cover_rects(ThreatState.THREAT, scan, Rect(0, 0, 192, 192), False, now=scan.ts)
        assert Rect(0, 0, 192, 192) not in covers
        started = time.monotonic()
        assert wait_for(lambda: time.monotonic() - started >= 3.2 and
                        time.monotonic() - results[-1].ts < 1.5, timeout=4.5)
        scan = results[-1]
        assert scan.ok and Rect(5, 5, 20, 10) in scan.sensitive
        assert Rect(0, 0, 192, 192) not in scan.stale
    finally:
        release.set()
        scanner.stop()
        scanner.join(5)
    assert not scanner.is_alive()


def test_ocr_result_is_discarded_when_tile_changes_and_changes_back():
    capture = MutableCapture()
    entered, release, next_release = threading.Event(), threading.Event(), threading.Event()
    results = []
    class Ocr:
        calls = 0
        def read(self, image, origin=(0, 0)):
            self.calls += 1
            if self.calls > 1:
                assert next_release.wait(5)
                return []
            entered.set()
            assert release.wait(5)
            return [(Rect(5, 5, 20, 10), 'fake public', .99)]
    scanner = Scanner(results.append, capture=capture, ocr=Ocr(),
                      classify=lambda lines: [(r, 'safe', 'public') for r, _, _ in lines],
                      get_foreground=lambda: 1, poll_interval=.02, settle_s=.02)
    scanner.start()
    try:
        assert entered.wait(4)
        capture.change(5, 5)
        assert wait_for(lambda: bool(scanner._job_dirty))
        with capture.lock:
            capture.frame[:] = 0
        assert wait_for(lambda: len(results) >= 3)
        release.set()
        assert wait_for(lambda: any(r.stale == (Rect(0, 0, 64, 64),) for r in results))
        assert not any(Rect(5, 5, 20, 10) in r.safe for r in results)
    finally:
        release.set()
        next_release.set()
        scanner.stop()
        scanner.join(3)


def test_foreground_switch_discards_inflight_ocr_and_shields_screen():
    capture = MutableCapture()
    entered, release, next_release = threading.Event(), threading.Event(), threading.Event()
    foreground, results = [1], []
    class Ocr:
        calls = 0
        def read(self, image, origin=(0, 0)):
            self.calls += 1
            if self.calls > 1:
                assert next_release.wait(5)
                return []
            entered.set()
            assert release.wait(5)
            return [(Rect(5, 5, 20, 10), 'fake public', .99)]
    scanner = Scanner(results.append, capture=capture, ocr=Ocr(),
                      classify=lambda lines: [(r, 'safe', 'public') for r, _, _ in lines],
                      get_foreground=lambda: foreground[0], poll_interval=.02, settle_s=.02)
    scanner.start()
    try:
        assert entered.wait(4)
        foreground[0] = 2
        assert wait_for(lambda: scanner._epoch > 0)
        assert results[-1].stale == (Rect(0, 0, 192, 192),)
        release.set()
        assert wait_for(lambda: scanner._job_thread is None or scanner._job_epoch == scanner._epoch)
        assert not any(Rect(5, 5, 20, 10) in r.safe for r in results)
    finally:
        release.set()
        next_release.set()
        scanner.stop()
        scanner.join(3)


def test_stalled_inference_fails_closed_after_timeout():
    capture = MutableCapture()
    entered, release = threading.Event(), threading.Event()
    class FakeClock:
        value = 0
        def __call__(self): return self.value
        def advance(self, amount): self.value += amount
    clock, results = FakeClock(), []
    class Ocr:
        def read(self, image, origin=(0, 0)):
            entered.set()
            assert release.wait(5)
            return []
    scanner = Scanner(results.append, capture=capture, ocr=Ocr(),
                      classify=lambda lines: [], get_foreground=lambda: 1, clock=clock)
    scanner.step()
    clock.advance(.2)
    scanner.step()
    try:
        assert entered.wait(3)
        clock.advance(61)
        scanner.step()
        assert not results[-1].ok
    finally:
        release.set()
        scanner._job_thread.join(3)
        scanner.stop()


def test_dead_inference_worker_fails_closed():
    class DeadThread:
        def is_alive(self): return False
    results = []
    scanner = Scanner(results.append)
    scanner._job_thread = DeadThread()
    scanner._processing_since = 0
    scanner._finish_job(1)
    assert scanner._job_thread is None
    assert results and not results[-1].ok


def test_rescan_during_inference_never_reuses_old_results():
    capture = MutableCapture()
    entered, release, second_release = threading.Event(), threading.Event(), threading.Event()
    results = []
    class Ocr:
        calls = 0
        def read(self, image, origin=(0, 0)):
            self.calls += 1
            entered.set()
            if self.calls == 1:
                assert release.wait(5)
                return [(Rect(5, 5, 20, 10), 'fake public', .99)]
            assert second_release.wait(5)
            return []
    scanner = Scanner(results.append, capture=capture, ocr=Ocr(),
                      classify=lambda lines: [(r, 'safe', 'public') for r, _, _ in lines],
                      get_foreground=lambda: 1, poll_interval=.02, settle_s=.02)
    scanner.start()
    try:
        assert entered.wait(4)
        scanner.request_rescan()
        assert wait_for(lambda: scanner._epoch > 0)
        release.set()
        assert wait_for(lambda: scanner._job_epoch == scanner._epoch and scanner._job_thread is not None)
        assert all(Rect(5, 5, 20, 10) not in r.safe for r in results)
        assert not results[-1].ok
    finally:
        release.set()
        second_release.set()
        scanner.stop()
        scanner.join(3)


def test_large_screen_becomes_partially_classified_before_full_scan_finishes():
    frame = np.zeros((720, 1280, 3), dtype=np.uint8)
    results = []
    first_done = threading.Event()
    release_later = threading.Event()
    class Capture:
        def grab(self): return frame.copy()
        def close(self): pass
    class Ocr:
        calls = 0
        def read(self, image, origin=(0, 0)):
            self.calls += 1
            if self.calls == 1:
                first_done.set()
                return [(Rect(5, 5, 20, 10), 'fake', .99)]
            assert release_later.wait(5)
            return []
    scanner = Scanner(results.append, capture=Capture(), ocr=Ocr(),
                      classify=lambda lines: [(r, 'sensitive', 'test') for r, _, _ in lines],
                      get_foreground=lambda: 1, poll_interval=.02, settle_s=.02)
    scanner.start()
    try:
        assert first_done.wait(4)
        assert wait_for(lambda: any(r.sensitive and r.stale for r in results))
        result = next(r for r in results if r.sensitive and r.stale)
        assert all(not (rect.x <= 5 < rect.x + rect.w and rect.y <= 5 < rect.y + rect.h)
                   for rect in result.stale)
    finally:
        release_later.set()
        scanner.stop()
        scanner.join(3)
