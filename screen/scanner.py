from __future__ import annotations

import ctypes
import logging
import threading
import time
from typing import Any, Callable

from core.contracts import Rect, ScanResult
from core.cover import _subtract
from intel.classify import classify as default_classify
from screen.capture import Capture
from screen.changes import ChangeDetector, rects_intersect
from screen.ocr import Ocr

logger = logging.getLogger(__name__)


def _add_disjoint(existing: list[Rect], additions: list[Rect]) -> list[Rect]:
    """Union rectangles without filling the gaps in an L-shaped region."""
    result = list(existing)
    for rect in additions:
        pieces = [rect]
        for covered in result:
            pieces = [part for piece in pieces for part in _subtract(piece, covered)]
            if not pieces:
                break
        result.extend(pieces)
    return result


def get_foreground_window_id() -> int:
    """Return the active window handle on Windows, or 0 if unavailable."""
    try:
        return int(ctypes.windll.user32.GetForegroundWindow())
    except (AttributeError, OSError):
        return 0


class Scanner(threading.Thread):
    """Monitor changed tiles while a separate worker scans bounded regions."""

    def __init__(
        self,
        on_scan: Callable[[ScanResult], None],
        classify: Callable[[list[tuple[Rect, str, float]]], list[tuple[Rect, str, str]]] = default_classify,
        capture: Capture | None = None,
        ocr: Ocr | None = None,
        detector: ChangeDetector | None = None,
        get_foreground: Callable[[], int] = get_foreground_window_id,
        clock: Callable[[], float] = time.monotonic,
        poll_interval: float = 0.1,
        settle_s: float = 0.15,
        max_wait_s: float = 0.75,
        heartbeat_s: float = 1.0,
        ocr_padding: int = 24,
        daemon: bool = True,
        pause_event: threading.Event | None = None,
    ) -> None:
        super().__init__(name="ghostscreen-scanner", daemon=daemon)
        self._on_scan = on_scan
        self._classify = classify
        self._capture = capture
        self._ocr = ocr
        self._detector = detector or ChangeDetector()
        self._get_foreground = get_foreground
        self._clock = clock
        self.poll_interval = poll_interval
        self.settle_s = settle_s
        self.max_wait_s = max_wait_s
        self.heartbeat_s = heartbeat_s
        self.ocr_padding = ocr_padding

        self._stop_event = threading.Event()
        self._pause_event = pause_event or threading.Event()
        self._reset_requested = threading.Event()
        self._publish_lock = threading.RLock()
        self._ignore_lock = threading.Lock()
        self._ignore_rects: tuple[Rect, ...] = ()

        self._safe: list[Rect] = []
        self._sensitive: list[Rect] = []
        self._stale: list[Rect] = []
        self._categories: dict[str, int] = {}
        self._last_ocr_ms: float = 0.0
        self._last_publish_ts: float = -heartbeat_s
        self._last_fg: int | None = None
        self._pending: list[Rect] = []
        self._last_change_ts: float | None = None
        self._pending_since: float | None = None
        self._last_frame: Any = None
        self._needs_rescan = False
        self._processing_since: float | None = None
        self._job_thread: threading.Thread | None = None
        self._job_lock = threading.Lock()
        self._job_result = None
        self._job_region: Rect | None = None
        self._job_dirty: list[Rect] = []
        self._epoch = 0
        self._job_epoch = 0
        self._job_timed_out = False

    def set_ignore(self, rect: Rect | None) -> None:
        """Ignore changes inside the given screen rect (e.g. our status window)."""
        with self._ignore_lock:
            self._ignore_rects = (rect,) if rect is not None else ()

    def _get_ignore(self) -> tuple[Rect, ...]:
        with self._ignore_lock:
            return self._ignore_rects

    def stop(self) -> None:
        """Request the scanner thread to stop."""
        with self._publish_lock:
            self._stop_event.set()

    def request_rescan(self) -> None:
        with self._publish_lock:
            self._reset_requested.set()

    def is_processing(self, now: float) -> bool:
        started = self._processing_since
        return started is not None and 0 <= now - started <= 60

    def _ensure_capture(self) -> Capture:
        if self._capture is None:
            self._capture = Capture()
        return self._capture

    def _ensure_ocr(self) -> Ocr:
        if self._ocr is None:
            self._ocr = Ocr()
        return self._ocr

    def _publish(self, now: float, ok: bool = True) -> None:
        with self._publish_lock:
            if self._stop_event.is_set():
                return
            ok = ok and not self._needs_rescan and not self._reset_requested.is_set()
            if ok:
                result = ScanResult(
                    ts=now,
                    safe=tuple(self._safe),
                    sensitive=tuple(self._sensitive),
                    stale=tuple(self._stale),
                    categories=dict(self._categories),
                    ocr_ms=self._last_ocr_ms,
                    ok=True,
                )
            else:
                result = ScanResult(ts=now, ok=False)
            self._last_publish_ts = now
            self._on_scan(result)

    def _drop_touching(self, rects: list[Rect], dirty: list[Rect]) -> list[Rect]:
        return [r for r in rects if not any(rects_intersect(r, d) for d in dirty)]

    def _pad_and_clamp(self, rect: Rect, w: int, h: int) -> Rect:
        p = self.ocr_padding
        x0 = max(0, rect.x - p)
        y0 = max(0, rect.y - p)
        x1 = min(w, rect.x + rect.w + p)
        y1 = min(h, rect.y + rect.h + p)
        return Rect(x=x0, y=y0, w=max(0, x1 - x0), h=max(0, y1 - y0))

    def _handle_failure(self, exc: Exception) -> None:
        # Log exception type only — never text or message payload.
        logger.warning("Scanner error: %s", type(exc).__name__)
        self._safe = []
        self._sensitive = []
        self._stale = []
        self._categories = {}
        self._pending = []
        self._last_change_ts = None
        self._pending_since = None
        self._needs_rescan = True
        self._epoch += 1
        self._detector.reset()
        self._publish(self._clock(), ok=False)

    def step(self) -> None:
        """Run one poll cycle (grab, detect changes, publish stale, OCR if settled)."""
        try:
            if self._reset_requested.is_set():
                with self._publish_lock:
                    self._reset_requested.clear()
                self._safe = []
                self._sensitive = []
                self._stale = []
                self._pending = []
                self._categories = {}
                self._last_change_ts = None
                self._pending_since = None
                self._needs_rescan = True
                self._epoch += 1
                self._detector.reset()
                self._publish(self._clock(), ok=False)
            capture = self._ensure_capture()
            frame = capture.grab()
            now = self._clock()
            h, w = frame.shape[:2]
            ignore = self._get_ignore()
            fg = self._get_foreground()
            self._last_frame = frame

            if self._last_fg is not None and fg != self._last_fg:
                self._last_fg = fg
                full = Rect(x=0, y=0, w=w, h=h)
                self._safe = []
                self._sensitive = []
                self._categories = {}
                self._stale = [full]
                self._pending = [full]
                self._last_change_ts = now
                self._pending_since = now
                self._epoch += 1
                self._detector.reset()
                self._detector.detect(frame, ignore=ignore)
                self._publish(now, ok=True)
                return

            self._last_fg = fg
            changed = self._detector.detect(frame, ignore=ignore)

            if changed:
                if self._job_thread is not None:
                    self._job_dirty = _add_disjoint(self._job_dirty, changed)
                if self._pending_since is None:
                    self._pending_since = now
                self._safe = self._drop_touching(self._safe, changed)
                self._stale = _add_disjoint(self._stale, changed)
                self._pending = _add_disjoint(self._pending, changed)
                self._last_change_ts = now
                # Publish stale tiles immediately before running OCR.
                self._publish(now, ok=True)
            self._finish_job(now)

            if self._job_thread is not None and self._processing_since is not None:
                if now - self._processing_since > 60 and not self._job_timed_out:
                    self._job_timed_out = True
                    self._handle_failure(TimeoutError())
                if now - self._last_publish_ts >= self.heartbeat_s:
                    self._publish(now, ok=True)
                return

            if self._pending and self._last_change_ts is not None:
                if ((now - self._last_change_ts) >= self.settle_s or
                        (self._pending_since is not None and now - self._pending_since >= self.max_wait_s)):
                    self._start_pending_ocr(frame, w, h)
                    return

            if (now - self._last_publish_ts) >= self.heartbeat_s:
                self._publish(now, ok=True)
        except Exception as exc:
            self._handle_failure(exc)

    def _start_pending_ocr(self, frame: Any, w: int, h: int) -> None:
        if self._stop_event.is_set():
            return
        if not self._pending:
            self._pending = []
            self._pending_since = None
            return

        first = self._pending[0]
        # Wider strips preserve label/value context and reduce per-crop OCR overhead.
        chunk = Rect(first.x, first.y, min(first.w, 960), min(first.h, 360))
        region = self._pad_and_clamp(chunk, w, h)
        if region.w <= 0 or region.h <= 0:
            self._pending = []
            self._pending_since = None
            self._stale = []
            self._publish(self._clock(), ok=True)
            return

        crop = frame[region.y : region.y + region.h, region.x : region.x + region.w].copy()
        # Padding supplies context, but only the core chunk becomes scanned.
        self._pending = [part for area in self._pending for part in _subtract(area, chunk)]
        self._pending_since = self._clock() if self._pending else None
        self._last_change_ts = self._pending_since
        self._job_dirty = []
        self._job_region = chunk
        self._job_epoch = self._epoch
        self._job_timed_out = False
        self._processing_since = self._clock()

        def infer():
            try:
                ocr = self._ensure_ocr()
                if self._stop_event.is_set():
                    return
                t0 = self._clock()
                lines = ocr.read(crop, origin=(region.x, region.y))
                elapsed = (self._clock() - t0) * 1000.0
                if self._stop_event.is_set():
                    return
                classified = self._classify(lines)
                result = (classified, elapsed, None)
            except Exception as exc:
                result = (None, 0.0, exc)
            with self._job_lock:
                self._job_result = result

        self._job_thread = threading.Thread(target=infer, name='ghostscreen-ocr', daemon=True)
        self._job_thread.start()

    def _finish_job(self, now: float) -> None:
        if self._job_thread is None or self._stop_event.is_set():
            return
        with self._job_lock:
            result = self._job_result
            self._job_result = None
        if result is None:
            if not self._job_thread.is_alive():
                self._job_thread = None
                self._processing_since = None
                self._handle_failure(RuntimeError('OCR worker stopped unexpectedly'))
            return
        region, epoch, dirty = self._job_region, self._job_epoch, self._job_dirty
        self._job_thread = None
        self._job_region = None
        self._job_dirty = []
        self._processing_since = None
        classified, elapsed, error = result
        if self._stop_event.is_set():
            return
        if epoch != self._epoch:
            return
        if error is not None:
            self._handle_failure(error)
            return
        self._last_ocr_ms = elapsed
        # Padding-only sensitive fragments might be clipped labels or genuine
        # secrets. Keep their area stale until a centered rescan resolves them.
        padding_sensitive = [item[0] for item in classified if item[1] == 'sensitive'
                             and not rects_intersect(item[0], region)
                             and not any(old.x <= item[0].x and old.y <= item[0].y and
                                         old.x + old.w >= item[0].x + item[0].w and
                                         old.y + old.h >= item[0].y + item[0].h
                                         for old in self._sensitive)]
        self._pending = _add_disjoint(self._pending, padding_sensitive)
        if padding_sensitive and self._pending_since is None:
            self._pending_since = now
            self._last_change_ts = now
        # Sensitive boxes crossing the core edge are retained in full.
        classified = [item for item in classified if rects_intersect(item[0], region)]
        invalid_sensitive = [item[0] for item in classified if item[1] == 'sensitive' and
                             any(rects_intersect(item[0], d) for d in dirty)]
        self._pending = _add_disjoint(self._pending, invalid_sensitive)
        if invalid_sensitive and self._pending_since is None:
            self._pending_since = now
            self._last_change_ts = now
        valid = [item for item in classified if not any(rects_intersect(item[0], d) for d in dirty)]
        self._apply_region_results(region, valid, dirty)
        self._stale = list(self._pending)
        if not self._pending:
            self._last_change_ts = None
            self._pending_since = None
            self._needs_rescan = False
        self._publish(now, ok=True)

    def _apply_region_results(
        self,
        region: Rect,
        classified: list[tuple[Rect, str, str]],
        dirty_during_ocr: tuple[Rect, ...] | list[Rect],
    ) -> None:
        drop_boxes = [region, *dirty_during_ocr]
        self._safe = self._drop_touching(self._safe, drop_boxes)
        # Keep a known secret covered when OCR misses it or a changed tile only
        # covers part of its old box. A clean, fully covering safe result may
        # replace it after the area has been rescanned.
        clean_safe = [rect for rect, label, _ in classified if label == 'safe']
        self._sensitive = [old for old in self._sensitive if not (
            not any(rects_intersect(old, d) for d in dirty_during_ocr) and
            any(r.x <= old.x and r.y <= old.y and r.x + r.w >= old.x + old.w and
                r.y + r.h >= old.y + old.h for r in clean_safe)
        )]

        counts: dict[str, int] = {}
        for rect, label, category in classified:
            counts[category] = counts.get(category, 0) + 1
            if label == "safe":
                self._safe.append(rect)
            elif label == "sensitive":
                if rect not in self._sensitive:
                    self._sensitive.append(rect)

        if len(drop_boxes) == 1 and region.w > 0 and region.h > 0:
            # Merge counts roughly; keep only counts (never text).
            for k, v in counts.items():
                self._categories[k] = v
        else:
            self._categories = counts

    def run(self) -> None:
        try:
            while not self._stop_event.is_set():
                if self._pause_event.is_set():
                    self._stop_event.wait(0.1)
                    continue
                tick_start = self._clock()
                self.step()
                elapsed = self._clock() - tick_start
                wait_s = max(0.0, self.poll_interval - elapsed)
                if wait_s > 0.0:
                    self._stop_event.wait(wait_s)
        finally:
            if self._capture is not None:
                self._capture.close()
