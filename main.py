import argparse
import ctypes
import math
import sys
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication
from pynput import keyboard

# Import Scanner (and thus screen.capture DPI awareness) before QApplication.
from core.contracts import Rect, ScanResult
from core.cover import cover_rects
from core.local_state import LocalStateServer
from core.threat import ThreatMachine, ThreatState
from core.workers import WorkerSupervisor
from intel.classify import classify
from overlay.window import Overlay
from overlay.win32 import exclude_from_capture, reassert_topmost
from screen.scanner import Scanner
from ui.status import StatusWindow
from vision.camera import CameraThread


class Hotkeys(QObject):
    panic = Signal()
    quit = Signal()
    mode = Signal()
    pause = Signal()

    def __init__(self, machine, toggle_mode, toggle_pause):
        super().__init__()
        self.machine = machine
        self._toggle_mode = toggle_mode
        self._toggle_pause = toggle_pause
        self.panic.connect(self.toggle_panic)
        self.mode.connect(self.change_mode)
        self.pause.connect(self.change_pause)

    @Slot()
    def toggle_panic(self):
        self.machine.toggle_panic()

    @Slot()
    def change_mode(self):
        self._toggle_mode()

    @Slot()
    def change_pause(self):
        self._toggle_pause()


def calculate_cover(state, scan, bounds, strict, recordable, now):
    if recordable and state != ThreatState.SAFE:
        return [bounds]
    return cover_rects(state, scan, bounds, strict, now=now)


def guarded_cover(state, scan, bounds, strict, recordable, now, paused, camera_ready, scanner_ready):
    if paused or not camera_ready or not scanner_ready:
        return [bounds]
    return calculate_cover(state, scan, bounds, strict, recordable, now)


def status_state(state, paused, camera_ready, scanner_ready):
    if state == ThreatState.PANIC:
        return 'PANIC'
    if paused:
        return 'PAUSED'
    if not camera_ready or not scanner_ready:
        return 'DEGRADED'
    return state.value


def demo_cover_state(state, paused, camera_ready, strict):
    covered = paused or not camera_ready or state != ThreatState.SAFE
    full = (paused or not camera_ready or state in (ThreatState.PANIC, ThreatState.DEGRADED)
            or (strict and state != ThreatState.SAFE))
    return covered, full


def demo_page_foreground():
    user32 = ctypes.windll.user32
    user32.GetForegroundWindow.restype = ctypes.c_void_p
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return None
    user32.GetWindowTextW.argtypes = (ctypes.c_void_p, ctypes.c_wchar_p, ctypes.c_int)
    title = ctypes.create_unicode_buffer(512)
    user32.GetWindowTextW(hwnd, title, len(title))
    if title.value.startswith('Demo Bank Portal (Fake Data)'):
        return 'bank'
    if title.value.startswith('Demo Team Chat (Fake Data)'):
        return 'chat'
    return None


def screen_bounds(geometry, ratio):
    return Rect(0, 0, math.ceil(geometry.width() * ratio), math.ceil(geometry.height() * ratio))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--relaxed', action='store_true')
    parser.add_argument('--recordable', action='store_true')
    parser.add_argument('--demo-pages', action='store_true')
    parser.add_argument('--debug-metrics', action='store_true',
                        help='Print detailed scan and overlay timings')
    args = parser.parse_args()
    if args.demo_pages and args.recordable:
        parser.error('--demo-pages and --recordable cannot be combined')

    local_state = LocalStateServer() if args.demo_pages else None
    if local_state:
        local_state.start()

    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)

    overlay = Overlay()
    if not args.recordable and not exclude_from_capture(int(overlay.winId())):
        print(
            'Could not exclude overlay from capture; use --recordable for full-shield testing.',
            file=sys.stderr,
        )
        return 1

    status = StatusWindow()
    # Keep the overlay behind the panel rather than cutting a hole in it.
    # If capture exclusion fails, hide the panel so it cannot contaminate OCR.
    status_enabled = args.recordable or exclude_from_capture(int(status.winId()))
    if status_enabled:
        status.show()
    else:
        print('Status panel unavailable: capture exclusion failed.', file=sys.stderr, flush=True)

    screen = app.primaryScreen()
    geometry, ratio = screen.geometry(), screen.devicePixelRatio()
    bounds = screen_bounds(geometry, ratio)
    display_signature = (geometry.width(), geometry.height(), ratio)

    paused = threading.Event()
    strict = not (args.relaxed or args.demo_pages)
    camera = WorkerSupervisor(lambda callback: CameraThread(callback, pause_event=paused),
                              lambda face, now: face.healthy and 0 <= now - face.ts < 1, paused)
    scanner = WorkerSupervisor(lambda callback: Scanner(on_scan=callback, classify=classify, pause_event=paused),
                               lambda scan, now: scan.ok and 0 <= now - scan.ts <= 3, paused)
    machine = ThreatMachine()
    def toggle_mode():
        nonlocal strict
        strict = not strict
        print('Mode:', 'strict' if strict else 'relaxed', flush=True)

    def toggle_pause():
        if paused.is_set():
            camera.clear()
            if not (args.recordable or args.demo_pages):
                if scanner.worker is not None:
                    scanner.worker.request_rescan()
                scanner.clear()
            paused.clear()
            print('Monitoring resumed; waiting for fresh results', flush=True)
        else:
            paused.set()
            print('Monitoring paused; full shield active', flush=True)

    hotkeys = Hotkeys(machine, toggle_mode, toggle_pause)
    hotkeys.quit.connect(app.quit)
    listener = keyboard.GlobalHotKeys(
        {
            '<ctrl>+<alt>+p': hotkeys.panic.emit,
            '<ctrl>+<alt>+q': hotkeys.quit.emit,
            '<ctrl>+<alt>+m': hotkeys.mode.emit,
            '<ctrl>+<alt>+s': hotkeys.pause.emit,
        }
    )

    previous_cover = None
    previous_state = machine.state
    previous_scan_ts = None
    last_topmost = 0.0
    previous_health = None
    last_activation_ms = None

    def tick():
        nonlocal previous_cover, previous_state, previous_scan_ts, last_topmost, previous_health, last_activation_ms
        nonlocal bounds, display_signature
        now = time.monotonic()
        camera.poll()
        if not (args.recordable or args.demo_pages):
            scanner.poll()
        current_screen = app.primaryScreen()
        if current_screen is None:
            # Keep the previous full-screen shield until display information returns.
            overlay.cover_all()
            previous_cover = None
            return
        current_geometry = current_screen.geometry()
        current_ratio = current_screen.devicePixelRatio()
        signature = (current_geometry.width(), current_geometry.height(), current_ratio)
        if signature != display_signature:
            display_signature = signature
            bounds = screen_bounds(current_geometry, current_ratio)
            previous_cover = None
            if not (args.recordable or args.demo_pages):
                if scanner.worker is not None:
                    scanner.worker.request_rescan()
                scanner.clear()
        face, camera_ready = camera.snapshot()
        live_scan, scanner_ready = (None, True) if (args.recordable or args.demo_pages) else scanner.snapshot()
        # Sample the clock after taking both snapshots; worker timestamps can
        # otherwise be newer than the timer's earlier timestamp.
        now = time.monotonic()
        health = (camera_ready, scanner_ready)
        if health != previous_health:
            print(f'[health] camera={"ready" if camera_ready else "unavailable"} '
                  f'scanner={"ready" if scanner_ready else "unavailable"}', flush=True)
            previous_health = health
        state = machine.update(face, now)

        scan = None if (args.recordable or args.demo_pages) else live_scan
        if local_state:
            local_state.covered, full_shield = demo_cover_state(state, paused.is_set(), camera_ready, strict)
            if local_state.covered and not demo_page_foreground():
                full_shield = True
            cover = [bounds] if full_shield else []
        else:
            cover = guarded_cover(state, scan, bounds, strict, args.recordable, now,
                                  paused.is_set(), camera_ready, scanner_ready)

        # Timing logs: numbers only, never screen text.
        if state != previous_state:
            if state == ThreatState.THREAT and face is not None:
                confirm_ms = (now - face.ts) * 1000.0
                last_activation_ms = confirm_ms
                print(
                    f'[state] {previous_state.value}->{state.value} '
                    f'face_result_to_tick_ms={confirm_ms:.1f} cover_rects={len(cover)}',
                    flush=True,
                )
            else:
                print(
                    f'[state] {previous_state.value}->{state.value} cover_rects={len(cover)}',
                    flush=True,
                )

        if cover != previous_cover:
            overlay_t0 = time.monotonic()
            overlay.set_cover(cover)
            overlay_ms = (time.monotonic() - overlay_t0) * 1000.0
            if args.debug_metrics and state in (ThreatState.THREAT, ThreatState.RECOVERY) and scan is not None and scan.stale:
                recover_ms = (time.monotonic() - scan.ts) * 1000.0
                print(
                    f'[recover] stale={len(scan.stale)} publish_to_overlay_ms={recover_ms:.1f} '
                    f'overlay_ms={overlay_ms:.1f} cover_rects={len(cover)}',
                    flush=True,
                )
            elif args.debug_metrics and state != previous_state:
                print(f'[overlay] set_cover_ms={overlay_ms:.1f} rects={len(cover)}', flush=True)
            previous_cover = cover
            if status_enabled:
                reassert_topmost(int(status.winId()))

        if cover and now - last_topmost >= 0.5:
            reassert_topmost(int(overlay.winId()))
            if status_enabled:
                reassert_topmost(int(status.winId()))
            last_topmost = now

        if status_enabled:
            display_state = status_state(state, paused.is_set(), camera_ready, scanner_ready)
            page_metrics = local_state.metrics.get(demo_page_foreground()) if local_state else None
            status.update_status(state=display_state, face_count=face.count if face else 0,
                                 mode='strict' if strict else 'relaxed',
                                 safe_count=len(scan.safe) if scan else 0,
                                 sensitive_count=len(scan.sensitive) if scan else 0,
                                 categories=scan.categories if scan else None,
                                 ocr_ms=scan.ocr_ms if scan else 0.0,
                                 activation_ms=last_activation_ms, now=now,
                                 scanning=(not (args.recordable or args.demo_pages) and scanner.worker is not None and
                                           scanner.worker.is_processing(now)),
                                 mask_metrics=page_metrics if page_metrics is not None else ((0, 0, False) if local_state else None))

        if args.debug_metrics and scan is not None and scan.ts != previous_scan_ts:
            previous_scan_ts = scan.ts
            if scan.ocr_ms > 0.0 or scan.stale or not scan.ok:
                print(
                    f'[scan] ok={scan.ok} ocr_ms={scan.ocr_ms:.0f} '
                    f'safe={len(scan.safe)} sensitive={len(scan.sensitive)} '
                    f'stale={len(scan.stale)}',
                    flush=True,
                )

        previous_state = state

    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(33)

    camera.start()
    if not (args.recordable or args.demo_pages):
        scanner.start()
    listener.start()
    print('Ctrl+Alt+P: panic; Ctrl+Alt+Q: quit; Ctrl+Alt+M: mode; Ctrl+Alt+S: pause', flush=True)
    try:
        return app.exec()
    finally:
        timer.stop()
        listener.stop()
        if not (args.recordable or args.demo_pages):
            scanner.stop()
        camera.stop()
        if not (args.recordable or args.demo_pages):
            scanner.join(timeout=3)
        camera.join(timeout=3)
        if local_state:
            local_state.close()
        status.close()
        overlay.hide()


if __name__ == '__main__':
    raise SystemExit(main())
