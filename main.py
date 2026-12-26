import argparse
import sys
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication
from pynput import keyboard

# Import Scanner (and thus screen.capture DPI awareness) before QApplication.
from core.contracts import Rect, ScanResult
from core.cover import cover_rects
from core.threat import ThreatMachine, ThreatState
from intel.classify import classify
from overlay.window import Overlay
from overlay.win32 import exclude_from_capture
from screen.scanner import Scanner
from vision.camera import CameraThread


class Hotkeys(QObject):
    panic = Signal()
    quit = Signal()

    def __init__(self, machine):
        super().__init__()
        self.machine = machine
        self.panic.connect(self.toggle_panic)

    @Slot()
    def toggle_panic(self):
        self.machine.toggle_panic()


def calculate_cover(state, scan, bounds, strict, recordable, now):
    if recordable and state != ThreatState.SAFE:
        return [bounds]
    return cover_rects(state, scan, bounds, strict, now=now)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--relaxed', action='store_true')
    parser.add_argument('--recordable', action='store_true')
    args = parser.parse_args()

    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)

    overlay = Overlay()
    if not args.recordable and not exclude_from_capture(int(overlay.winId())):
        print(
            'Could not exclude overlay from capture; use --recordable for full-shield testing.',
            file=sys.stderr,
        )
        return 1

    screen = app.primaryScreen()
    geometry, ratio = screen.geometry(), screen.devicePixelRatio()
    bounds = Rect(0, 0, round(geometry.width() * ratio), round(geometry.height() * ratio))

    lock = threading.Lock()
    latest = {'face': None, 'scan': None}

    def on_face(face):
        with lock:
            latest['face'] = face

    def on_scan(scan):
        with lock:
            latest['scan'] = scan

    camera = CameraThread(on_face)
    scanner = Scanner(on_scan=on_scan, classify=classify)
    machine = ThreatMachine()
    hotkeys = Hotkeys(machine)
    hotkeys.quit.connect(app.quit)
    listener = keyboard.GlobalHotKeys(
        {
            '<ctrl>+<alt>+p': hotkeys.panic.emit,
            '<ctrl>+<alt>+q': hotkeys.quit.emit,
        }
    )

    previous_cover = None
    previous_state = machine.state
    previous_scan_ts = None

    def tick():
        nonlocal previous_cover, previous_state, previous_scan_ts
        with lock:
            face = latest['face']
            live_scan = latest['scan']

        now = time.monotonic()
        state = machine.update(face, now)

        scan = None if args.recordable else live_scan
        cover = calculate_cover(state, scan, bounds, not args.relaxed, args.recordable, now)

        # Timing logs: numbers only, never screen text.
        if state != previous_state:
            if state == ThreatState.THREAT and face is not None:
                confirm_ms = (now - face.ts) * 1000.0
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
            if state in (ThreatState.THREAT, ThreatState.RECOVERY) and scan is not None and scan.stale:
                recover_ms = (time.monotonic() - scan.ts) * 1000.0
                print(
                    f'[recover] stale={len(scan.stale)} publish_to_overlay_ms={recover_ms:.1f} '
                    f'overlay_ms={overlay_ms:.1f} cover_rects={len(cover)}',
                    flush=True,
                )
            elif state != previous_state:
                print(f'[overlay] set_cover_ms={overlay_ms:.1f} rects={len(cover)}', flush=True)
            previous_cover = cover

        if scan is not None and scan.ts != previous_scan_ts:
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
    if not args.recordable:
        scanner.start()
    listener.start()
    print('GhostScreen running. Ctrl+Alt+P: panic shield; Ctrl+Alt+Q: quit', flush=True)
    try:
        return app.exec()
    finally:
        timer.stop()
        listener.stop()
        if not args.recordable:
            scanner.stop()
        camera.stop()
        if not args.recordable:
            scanner.join(timeout=3)
        camera.join(timeout=3)
        overlay.hide()


if __name__ == '__main__':
    raise SystemExit(main())
