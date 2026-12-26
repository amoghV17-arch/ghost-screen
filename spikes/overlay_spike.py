import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import mss
import mss.tools
from PySide6.QtCore import QTimer
from PySide6.QtWidgets import QApplication

from core.contracts import Rect
from overlay.win32 import exclude_from_capture
from overlay.window import Overlay


def main():
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    screen = app.primaryScreen()
    ratio = screen.devicePixelRatio()
    with mss.mss() as capture:
        monitor = capture.monitors[1]
        w, h = monitor['width'], monitor['height']
    # Two rectangular holes, leaving a central strip of cover between them.
    x1, x2, x3, x4 = w // 8, 3 * w // 8, 5 * w // 8, 7 * w // 8
    y1, y2 = h // 3, 2 * h // 3
    overlay = Overlay()
    overlay.set_cover([Rect(0, 0, w, y1), Rect(0, y2, w, h-y2),
                       Rect(0, y1, x1, y2-y1), Rect(x2, y1, x3-x2, y2-y1),
                       Rect(x4, y1, w-x4, y2-y1)])
    print(f"capture exclusion read-back: {exclude_from_capture(int(overlay.winId()))}; devicePixelRatio: {ratio}", flush=True)

    def grab():
        with mss.mss() as capture:
            shot = capture.grab(capture.monitors[1])
            mss.tools.to_png(shot.rgb, shot.size, output=str(Path(__file__).with_name('out.png')))

    QTimer.singleShot(1000, grab)
    QTimer.singleShot(8000, app.quit)
    return app.exec()


if __name__ == '__main__':
    raise SystemExit(main())
