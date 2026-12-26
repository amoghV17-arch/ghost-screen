from __future__ import annotations

import ctypes
import logging
import threading
import time
from typing import Any, Callable

from core.contracts import Rect, ScanResult
from intel.classify import classify as default_classify
from screen.capture import Capture
from screen.changes import ChangeDetector, merge_rects, rects_intersect, union_rect
from screen.ocr import Ocr

logger = logging.getLogger(__name__)


def get_foreground_window_id() -> int:
    """Return the active window handle on Windows, or 0 if unavailable."""
    try:
        return int(ctypes.windll.user32.GetForegroundWindow())
    except (AttributeError, OSError):
        return 0


class Scanner(threading.Thread):
    """Captures the screen at 10 Hz, tracks changed tiles, and runs settled OCR."""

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
        self._publish_lock = threading.Lock()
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

    def set_ignore(self, rect: Rect | None) -> None:
        """Ignore changes inside the given screen rect (e.g. our status window)."""
        with self._ignore_lock:
            self._ignore_rects = (rect,) if rect is not None else ()

    def _get_ignore(self) -> tuple[Rect, ...]:
        with self._ignore_lock:
            return self._ignore_rects

    def stop(self) -> None:
        """Request the scanner thread to stop."""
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

    def _publish(self, now: float, ok: bool = True, cover_all: Rect | None = None) -> None:
        with self._publish_lock:
            ok = ok and not self._needs_rescan and not self._reset_requested.is_set()
            if ok:
                result = ScanResult(
                    ts=now,
                    safe=tuple(self._safe),
                    sensitive=tuple(self._sensitive),
                    stale=(cover_all,) if cover_all is not None else tuple(self._stale),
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
                self._detector.reset()
                self._detector.detect(frame, ignore=ignore)
                self._publish(now, ok=True)
                return

            self._last_fg = fg
            changed = self._detector.detect(frame, ignore=ignore)

            if changed:
                if self._pending_since is None:
                    self._pending_since = now
                self._safe = self._drop_touching(self._safe, changed)
                self._sensitive = self._drop_touching(self._sensitive, changed)
                self._stale = merge_rects(self._stale + changed)
                self._pending = merge_rects(self._pending + changed)
                self._last_change_ts = now
                # Publish stale tiles immediately before running OCR.
                self._publish(now, ok=True)
                if now - self._pending_since < self.max_wait_s:
                    return

            if self._pending and self._last_change_ts is not None:
                if ((now - self._last_change_ts) >= self.settle_s or
                        (self._pending_since is not None and now - self._pending_since >= self.max_wait_s)):
                    self._run_pending_ocr(capture, frame, w, h, ignore)
                    return

            if (now - self._last_publish_ts) >= self.heartbeat_s:
                self._publish(now, ok=True)
        except Exception as exc:
            self._handle_failure(exc)

    def _run_pending_ocr(
        self,
        capture: Capture,
        frame: Any,
        w: int,
        h: int,
        ignore: tuple[Rect, ...],
    ) -> None:
        self._processing_since = self._clock()
        try:
            self._run_pending_ocr_impl(capture, frame, w, h, ignore)
        finally:
            self._processing_since = None

    def _run_pending_ocr_impl(
        self,
        capture: Capture,
        frame: Any,
        w: int,
        h: int,
        ignore: tuple[Rect, ...],
    ) -> None:
        raw_box = union_rect(self._pending)
        if raw_box is None:
            self._pending = []
            self._pending_since = None
            return

        region = self._pad_and_clamp(raw_box, w, h)
        if region.w <= 0 or region.h <= 0:
            self._pending = []
            self._pending_since = None
            self._stale = []
            self._publish(self._clock(), ok=True)
            return

        # The scanner cannot poll while inference runs; close every hole first.
        self._publish(self._clock(), cover_all=Rect(0, 0, w, h))
        if self._stop_event.is_set():
            return
        crop = frame[region.y : region.y + region.h, region.x : region.x + region.w]
        ocr = self._ensure_ocr()
        if self._stop_event.is_set():
            return
        t0 = self._clock()
        lines = ocr.read(crop, origin=(region.x, region.y))
        if self._stop_event.is_set():
            return
        self._last_ocr_ms = (self._clock() - t0) * 1000.0

        # Classify before the final capture so changes during either operation are detected.
        classified = self._classify(lines)
        if self._stop_event.is_set():
            return
        after_frame = capture.grab()
        after_now = self._clock()
        ah, aw = after_frame.shape[:2]
        if ah == h and aw == w:
            dirty_during_ocr = self._detector.changed_tiles_between(
                frame,
                after_frame,
                ignore=ignore,
            )
        else:
            dirty_during_ocr = [Rect(x=0, y=0, w=aw, h=ah)]

        foreground_after = self._get_foreground()
        if foreground_after != self._last_fg:
            dirty_during_ocr = [Rect(0, 0, aw, ah)]
            self._last_fg = foreground_after

        # Advance only after recording all changed tiles across the whole screen.
        self._detector.detect(after_frame, ignore=ignore)
        self._last_frame = after_frame

        if dirty_during_ocr:
            # Discard OCR results touching tiles that changed mid-scan.
            classified = [
                item
                for item in classified
                if not any(rects_intersect(item[0], d) for d in dirty_during_ocr)
            ]
            self._apply_region_results(region, classified, dirty_during_ocr)
            self._pending = merge_rects(dirty_during_ocr)
            self._stale = merge_rects(dirty_during_ocr)
            self._last_change_ts = after_now
            self._pending_since = after_now
            self._publish(after_now, ok=True)
            return

        self._apply_region_results(region, classified, ())
        self._pending = []
        self._pending_since = None
        self._stale = []
        self._last_change_ts = None
        self._needs_rescan = False
        self._publish(after_now, ok=True)

    def _apply_region_results(
        self,
        region: Rect,
        classified: list[tuple[Rect, str, str]],
        dirty_during_ocr: tuple[Rect, ...] | list[Rect],
    ) -> None:
        drop_boxes = [region, *dirty_during_ocr]
        self._safe = self._drop_touching(self._safe, drop_boxes)
        self._sensitive = self._drop_touching(self._sensitive, drop_boxes)

        counts: dict[str, int] = {}
        for rect, label, category in classified:
            counts[category] = counts.get(category, 0) + 1
            if label == "safe":
                self._safe.append(rect)
            elif label == "sensitive":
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
