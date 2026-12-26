import argparse
import sys
import threading
import time

from PySide6.QtCore import QObject, QTimer, Signal, Slot
from PySide6.QtWidgets import QApplication
from pynput import keyboard

from core.contracts import Rect, ScanResult
from core.cover import cover_rects
from core.threat import ThreatMachine
from overlay.window import Overlay
from overlay.win32 import exclude_from_capture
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


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--relaxed', action='store_true')
    parser.add_argument('--recordable', action='store_true')
    parser.add_argument('--demo-holes', action='store_true', help='Use unsafe fixed test holes with fake content only')
    args = parser.parse_args()
    if args.recordable and args.demo_holes:
        parser.error('--recordable cannot use demo holes: screen changes cannot be tracked safely')
    app = QApplication(sys.argv[:1])
    app.setQuitOnLastWindowClosed(False)
    overlay = Overlay()
    if not args.recordable and not exclude_from_capture(int(overlay.winId())):
        print('Could not exclude overlay from capture; use --recordable for full-shield testing.', file=sys.stderr)
        return 1
    screen = app.primaryScreen()
    geometry, ratio = screen.geometry(), screen.devicePixelRatio()
    bounds = Rect(0, 0, round(geometry.width() * ratio), round(geometry.height() * ratio))
    lock = threading.Lock()
    latest = {'face': None}
    def on_face(face):
        with lock:
            latest['face'] = face
    camera = CameraThread(on_face)
    machine = ThreatMachine()
    hotkeys = Hotkeys(machine)
    hotkeys.quit.connect(app.quit)
    listener = keyboard.GlobalHotKeys({'<ctrl>+<alt>+p': hotkeys.panic.emit,
                                       '<ctrl>+<alt>+q': hotkeys.quit.emit})
    previous = None
    def tick():
        nonlocal previous
        with lock:
            face = latest['face']
        now = time.monotonic()
        state = machine.update(face, now)
        # Person B's scanner is not integrated. Unknown scans fail closed.
        scan = None
        if args.demo_holes:
            scan = ScanResult(now, safe=(Rect(bounds.w // 8, bounds.h // 3, bounds.w // 4, bounds.h // 3),
                                         Rect(5 * bounds.w // 8, bounds.h // 3, bounds.w // 4, bounds.h // 3)))
        cover = cover_rects(state, scan, bounds, not args.relaxed, now=now)
        if cover != previous:
            overlay.set_cover(cover)
            previous = cover
    timer = QTimer()
    timer.timeout.connect(tick)
    timer.start(33)
    camera.start()
    listener.start()
    print('Ctrl+Alt+P: panic shield; Ctrl+Alt+Q: quit', flush=True)
    try:
        return app.exec()
    finally:
        timer.stop()
        listener.stop()
        camera.stop()
        camera.join(timeout=3)
        overlay.hide()


if __name__ == '__main__':
    raise SystemExit(main())
