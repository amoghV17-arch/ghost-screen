import logging

import numpy as np

from core.contracts import Rect, ScanResult
from screen.scanner import Scanner


def test_scanner_uses_intel_classify_by_default():
    scanner = Scanner(on_scan=lambda _r: None)
    assert scanner._classify.__module__ == "intel.classify"


def _solid(h=192, w=256, color=(0, 0, 0)):
    frame = np.empty((h, w, 3), dtype=np.uint8)
    frame[:] = color
    return frame


class FakeClock:
    def __init__(self, start=10.0):
        self.t = start

    def __call__(self):
        return self.t

    def advance(self, dt):
        self.t += dt


class FakeCapture:
    def __init__(self, frames):
        self.frames = list(frames)
        self.idx = 0
        self.closed = False

    def grab(self):
        if self.idx < len(self.frames):
            frame = self.frames[self.idx]
            self.idx += 1
            return frame
        return self.frames[-1]

    def close(self):
        self.closed = True


class FakeOcr:
    def __init__(self, fn=None):
        self.calls = []
        self.fn = fn or (lambda img, origin: [])

    def read(self, img, origin=(0, 0)):
        self.calls.append((img.shape, origin))
        return self.fn(img, origin)


def finish_job(scanner):
    assert scanner._job_thread is not None
    scanner._job_thread.join(3)
    assert not scanner._job_thread.is_alive()
    scanner.step()


def test_change_publishes_stale_immediately_then_ocrs_after_settle():
    clock = FakeClock(0.0)
    f1 = _solid(128, 128)
    f2 = f1.copy()
    f2[10:40, 10:40] = (255, 255, 255)
    cap = FakeCapture([f1, f1, f1, f2, f2, f2, f2])
    ocr = FakeOcr(
        lambda img, origin: [(Rect(origin[0] + 2, origin[1] + 2, 20, 10), "public", 0.9)]
    )
    results: list[ScanResult] = []
    fg = [1]

    scanner = Scanner(
        on_scan=results.append,
        classify=lambda lines: [(r, "safe", "public") for r, _t, _c in lines],
        capture=cap,
        ocr=ocr,
        get_foreground=lambda: fg[0],
        clock=clock,
        settle_s=0.15,
        heartbeat_s=1.0,
        ocr_padding=8,
    )

    # First frame: immediate full-screen stale before OCR
    scanner.step()
    assert len(results) == 1
    assert results[-1].stale == (Rect(0, 0, 128, 128),)
    assert ocr.calls == []

    # Settle after 0.2s -> OCR runs and clears stale
    clock.advance(0.2)
    scanner.step()
    finish_job(scanner)
    assert len(ocr.calls) == 1
    assert len(results) == 2
    assert results[-1].stale == ()
    assert results[-1].safe == (Rect(2, 2, 20, 10),)

    # Change in top-left tile drops touching safe rect and publishes stale immediately
    clock.advance(0.1)
    scanner.step()
    assert len(results) == 3
    assert results[-1].safe == ()
    assert results[-1].stale == (Rect(0, 0, 64, 64),)
    assert len(ocr.calls) == 1

    # Not yet settled (0.05s) -> still no OCR
    clock.advance(0.05)
    scanner.step()
    assert len(ocr.calls) == 1

    # Settled (0.15s total) -> OCR runs again on padded region
    clock.advance(0.10)
    scanner.step()
    finish_job(scanner)
    assert len(ocr.calls) == 2
    assert results[-1].stale == ()
    assert results[-1].safe == (Rect(2, 2, 20, 10),)


def test_foreground_change_drops_cache_and_rescans_full_screen():
    clock = FakeClock(0.0)
    f = _solid(128, 128)
    cap = FakeCapture([f, f, f])
    ocr = FakeOcr(
        lambda img, origin: [(Rect(5, 5, 20, 10), "ok", 0.95)]
    )
    results: list[ScanResult] = []
    fg = [100]

    scanner = Scanner(
        on_scan=results.append,
        classify=lambda lines: [(r, "safe", "public") for r, _t, _c in lines],
        capture=cap,
        ocr=ocr,
        get_foreground=lambda: fg[0],
        clock=clock,
        settle_s=0.15,
    )

    scanner.step()
    clock.advance(0.2)
    scanner.step()
    finish_job(scanner)
    assert results[-1].safe == (Rect(5, 5, 20, 10),)

    fg[0] = 200
    clock.advance(0.1)
    scanner.step()
    assert results[-1].safe == ()
    assert results[-1].stale == (Rect(0, 0, 128, 128),)


def test_pixels_changed_during_ocr_discards_dirty_tiles():
    clock = FakeClock(0.0)
    f1 = _solid(128, 128)
    f2 = f1.copy()
    f2[10:40, 10:40] = (255, 255, 255)
    # First grab returns f1, settle grab returns f1, post-OCR grab returns f2 (changed mid-scan)
    cap = FakeCapture([f1, f1, f2])
    ocr = FakeOcr(
        lambda img, origin: [(Rect(12, 12, 20, 10), "stale", 0.9)]
    )
    results: list[ScanResult] = []

    scanner = Scanner(
        on_scan=results.append,
        classify=lambda lines: [(r, "safe", "public") for r, _t, _c in lines],
        capture=cap,
        ocr=ocr,
        get_foreground=lambda: 1,
        clock=clock,
        settle_s=0.15,
    )

    scanner.step()
    clock.advance(0.2)
    scanner.step()
    finish_job(scanner)
    assert results[-1].safe == ()
    assert results[-1].stale == (Rect(0, 0, 64, 64),)


def test_set_ignore_skips_status_window_changes():
    clock = FakeClock(0.0)
    f1 = _solid(128, 128)
    f2 = f1.copy()
    f2[10:40, 10:40] = (255, 255, 255)
    cap = FakeCapture([f1, f1, f2])
    ocr = FakeOcr()
    results: list[ScanResult] = []

    scanner = Scanner(
        on_scan=results.append,
        capture=cap,
        ocr=ocr,
        get_foreground=lambda: 1,
        clock=clock,
        settle_s=0.15,
        heartbeat_s=10.0,
    )
    scanner.set_ignore(Rect(0, 0, 64, 64))

    scanner.step()
    clock.advance(0.2)
    scanner.step()
    finish_job(scanner)
    count_before = len(results)
    clock.advance(0.1)
    scanner.step()
    assert len(results) == count_before


def test_heartbeat_republishes_with_fresh_timestamp():
    clock = FakeClock(0.0)
    f = _solid(128, 128)
    cap = FakeCapture([f])
    ocr = FakeOcr()
    results: list[ScanResult] = []

    scanner = Scanner(
        on_scan=results.append,
        capture=cap,
        ocr=ocr,
        get_foreground=lambda: 1,
        clock=clock,
        settle_s=0.15,
        heartbeat_s=1.0,
    )

    scanner.step()
    clock.advance(0.2)
    scanner.step()
    finish_job(scanner)
    assert len(results) == 2
    t_ocr = results[-1].ts

    clock.advance(0.5)
    scanner.step()
    assert len(results) == 2

    clock.advance(0.6)
    scanner.step()
    assert len(results) == 3
    assert results[-1].ts > t_ocr
    assert results[-1].ok is True


def test_resuming_requires_full_fresh_scan():
    clock = FakeClock(0)
    frame = _solid(128, 128)
    results = []
    scanner = Scanner(results.append, capture=FakeCapture([frame]), ocr=FakeOcr(),
                      get_foreground=lambda: 1, clock=clock)
    scanner.step()
    clock.advance(.2)
    scanner.step()
    finish_job(scanner)
    assert results[-1].ok
    scanner.request_rescan()
    clock.advance(.1)
    scanner.step()
    assert not results[-1].ok
    clock.advance(.2)
    scanner.step()
    finish_job(scanner)
    assert results[-1].ok


def test_exception_publishes_not_ok_logs_type_only_and_keeps_running(caplog):
    clock = FakeClock(0.0)
    f = _solid(128, 128)
    cap = FakeCapture([f])

    class BoomOcr:
        def __init__(self):
            self.fail = True

        def read(self, img, origin=(0, 0)):
            if self.fail:
                self.fail = False
                raise RuntimeError("SECRET_OCR_TEXT_DO_NOT_LOG")
            return []

    results: list[ScanResult] = []
    scanner = Scanner(
        on_scan=results.append,
        capture=cap,
        ocr=BoomOcr(),
        get_foreground=lambda: 1,
        clock=clock,
        settle_s=0.15,
    )

    with caplog.at_level(logging.WARNING):
        scanner.step()
        clock.advance(0.2)
        scanner.step()
        finish_job(scanner)
        assert results[-1].ok is False
        assert results[-1].safe == ()
        assert "RuntimeError" in caplog.text
        assert "SECRET_OCR_TEXT_DO_NOT_LOG" not in caplog.text

        # A later heartbeat cannot clear the failure without a full rescan.
        clock.advance(1.1)
        scanner.step()
        assert results[-1].ok is False
        clock.advance(0.2)
        scanner.step()
        finish_job(scanner)
        assert results[-1].ok is True


def test_changes_outside_ocr_region_invalidate_cached_safe_during_classification():
    clock = FakeClock(0.0)
    initial = _solid(128, 256)
    local_change = initial.copy()
    local_change[10:40, 10:40] = 255
    outside_change = local_change.copy()
    outside_change[10:40, 200:230] = 255
    cap = FakeCapture([initial, initial, initial, local_change, local_change, outside_change])
    results = []
    ocr = FakeOcr(lambda img, origin: [(Rect(200, 10, 20, 10), 'public', .9)] if origin == (0, 0) else [])
    scanner = Scanner(results.append, classify=lambda lines: [(r, 'safe', 'public') for r, _, _ in lines],
                      capture=cap, ocr=ocr, get_foreground=lambda: 1, clock=clock, ocr_padding=0)
    scanner.step()
    clock.advance(.2)
    scanner.step()
    finish_job(scanner)
    assert results[-1].safe == (Rect(200, 10, 20, 10),)
    clock.advance(.1)
    scanner.step()
    clock.advance(.2)
    scanner.step()
    finish_job(scanner)
    assert results[-1].safe == ()
    assert results[-1].stale == (Rect(192, 0, 64, 64),)


def test_foreground_change_during_classification_re_covers_entire_screen():
    clock = FakeClock(0)
    frame = _solid(128, 128)
    fg = [1]
    results = []
    def classify(lines):
        fg[0] = 2
        return [(r, 'safe', 'public') for r, _, _ in lines]
    scanner = Scanner(results.append, classify=classify, capture=FakeCapture([frame]),
                      ocr=FakeOcr(lambda img, origin: [(Rect(5, 5, 20, 10), 'public', .9)]),
                      get_foreground=lambda: fg[0], clock=clock)
    scanner.step()
    clock.advance(.2)
    scanner.step()
    finish_job(scanner)
    assert results[-1].safe == ()
    assert results[-1].stale == (Rect(0, 0, 128, 128),)


def test_scanner_keeps_changed_region_stale_while_ocr_is_in_progress():
    clock = FakeClock(0)
    frame = _solid(128, 256)
    results = []
    def read(_img, _origin):
        assert results[-1].stale == (Rect(0, 0, 64, 64),)
        return []
    capture = FakeCapture([frame])
    scanner = Scanner(results.append, capture=capture, ocr=FakeOcr(read),
                      get_foreground=lambda: 1, clock=clock)
    scanner._last_fg = 1
    scanner._pending = [Rect(0, 0, 64, 64)]
    scanner._stale = [Rect(0, 0, 64, 64)]
    scanner._safe = [Rect(200, 10, 20, 10)]
    scanner._publish(clock())
    scanner._start_pending_ocr(frame, 256, 128)
    scanner._job_thread.join(3)
    scanner._finish_job(clock())
    assert results[-1].ok and not results[-1].stale


def test_stop_during_ocr_does_not_classify_or_publish_result():
    import threading
    entered, release = threading.Event(), threading.Event()
    results, classified = [], []
    def read(_img, _origin):
        entered.set()
        assert release.wait(3)
        return [(Rect(0, 0, 10, 10), 'fake', .9)]
    scanner = Scanner(results.append, capture=FakeCapture([_solid(64, 64)]),
                      ocr=FakeOcr(read), classify=lambda lines: classified.append(lines) or [],
                      get_foreground=lambda: 1, settle_s=0, poll_interval=.01)
    scanner.start()
    assert entered.wait(3)
    scanner.stop()
    count = len(results)
    release.set()
    scanner.join(3)
    assert not scanner.is_alive()
    assert not classified
    assert len(results) == count


def test_rescan_request_waits_for_inflight_publication():
    import threading
    entered, release, requested = threading.Event(), threading.Event(), threading.Event()
    def on_scan(_result):
        entered.set()
        assert release.wait(3)
    scanner = Scanner(on_scan)
    publisher = threading.Thread(target=lambda: scanner._publish(1))
    publisher.start()
    assert entered.wait(3)
    requester = threading.Thread(target=lambda: (scanner.request_rescan(), requested.set()))
    requester.start()
    try:
        assert not requested.wait(.1)
    finally:
        release.set()
        publisher.join(3)
        requester.join(3)
    assert requested.is_set()
    assert scanner._reset_requested.is_set()


def test_continuous_pixel_changes_do_not_starve_ocr():
    clock = FakeClock(0)
    frames = [_solid(64, 64, color=(i, i, i)) for i in range(20)]
    ocr = FakeOcr()
    scanner = Scanner(lambda _: None, capture=FakeCapture(frames), ocr=ocr,
                      get_foreground=lambda: 1, clock=clock, settle_s=.15)
    for _ in range(12):
        scanner.step()
        if scanner._job_thread:
            scanner._job_thread.join(1)
        clock.advance(.1)
    assert ocr.calls, 'OCR must run even while pixels continue changing'


def test_unaffected_safe_text_can_appear_while_another_tile_keeps_changing():
    clock = FakeClock(0)
    frame_a = _solid(64, 128)
    frame_b = frame_a.copy()
    frame_b[20, 90] = 255
    capture = FakeCapture([frame_a, frame_b] * 20)
    ocr = FakeOcr(lambda _img, _origin: [(Rect(4, 4, 30, 12), 'fake public', .99)])
    results = []
    scanner = Scanner(results.append, capture=capture, ocr=ocr,
                      classify=lambda lines: [(rect, 'safe', 'public') for rect, _, _ in lines],
                      get_foreground=lambda: 1, clock=clock)
    for _ in range(12):
        scanner.step()
        if scanner._job_thread:
            scanner._job_thread.join(1)
        clock.advance(.1)
    assert any(Rect(4, 4, 30, 12) in result.safe and
               Rect(64, 0, 64, 64) in result.stale for result in results)


def test_changed_tile_does_not_uncover_rest_of_known_sensitive_line():
    clock = FakeClock(0)
    first = _solid(64, 128)
    changed = first.copy()
    changed[10:20, 70:80] = 255
    scanner = Scanner(lambda _: None, capture=FakeCapture([first, changed]),
                      ocr=FakeOcr(), get_foreground=lambda: 1, clock=clock)
    scanner.step()
    scanner._pending = []
    scanner._stale = []
    scanner._sensitive = [Rect(50, 10, 40, 10)]
    clock.advance(.1)
    scanner.step()
    assert Rect(50, 10, 40, 10) in scanner._sensitive


def test_rescan_that_misses_text_keeps_known_sensitive_covered():
    scanner = Scanner(lambda _: None)
    secret = Rect(10, 10, 30, 10)
    scanner._sensitive = [secret]
    scanner._apply_region_results(Rect(0, 0, 100, 100), [], ())
    assert secret in scanner._sensitive


def test_changed_ocr_sensitive_line_keeps_its_entire_extent_stale():
    scanner = Scanner(lambda _: None)
    class Finished:
        def is_alive(self): return False
    scanner._job_thread = Finished()
    scanner._job_region = Rect(0, 0, 128, 64)
    scanner._job_dirty = [Rect(64, 0, 64, 64)]
    secret = Rect(50, 10, 40, 10)
    scanner._job_result = ([(secret, 'sensitive', 'test')], 1.0, None)
    scanner._finish_job(1)
    assert secret in scanner._stale


def test_first_scan_keeps_widely_spaced_label_and_value_in_same_crop():
    clock = FakeClock(0)
    frame = _solid(360, 1280)
    def read(image, origin):
        label = (Rect(600, 50, 120, 20), 'Account Balance:', .99)
        value = (Rect(800, 50, 100, 20), '42000', .99)
        return [label, value] if image.shape[1] >= 900 else [label]
    results = []
    scanner = Scanner(results.append, capture=FakeCapture([frame]), ocr=FakeOcr(read),
                      get_foreground=lambda: 1, clock=clock)
    scanner.step()
    clock.advance(.2)
    scanner.step()
    finish_job(scanner)
    assert Rect(800, 50, 100, 20) in results[-1].sensitive


def test_padding_only_ocr_fragment_does_not_create_false_sensitive_cover():
    scanner = Scanner(lambda _: None)
    class Finished:
        def is_alive(self): return False
    scanner._job_thread = Finished()
    scanner._job_region = Rect(0, 360, 960, 360)
    fragment = Rect(76, 744, 63, 14)
    scanner._job_result = ([(fragment, 'sensitive', 'test')], 1.0, None)
    scanner._finish_job(1)
    assert fragment not in scanner._sensitive
    assert fragment in scanner._stale


def test_sensitive_box_crossing_chunk_boundary_remains_covered():
    scanner = Scanner(lambda _: None)
    class Finished:
        def is_alive(self): return False
    scanner._job_thread = Finished()
    scanner._job_region = Rect(0, 360, 960, 360)
    secret = Rect(80, 710, 100, 25)
    scanner._job_result = ([(secret, 'sensitive', 'test')], 1.0, None)
    scanner._finish_job(1)
    assert secret in scanner._sensitive


def test_padding_fragment_already_covered_sensitive_does_not_trigger_rescan_loop():
    scanner = Scanner(lambda _: None)
    class Finished:
        def is_alive(self): return False
    scanner._job_thread = Finished()
    scanner._job_region = Rect(0, 360, 960, 360)
    scanner._sensitive = [Rect(73, 735, 68, 24)]
    scanner._job_result = ([(Rect(76, 744, 63, 14), 'sensitive', 'test')], 1.0, None)
    scanner._finish_job(1)
    assert not scanner._pending
