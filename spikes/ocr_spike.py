"""Timing spike for local full-screen, cropped, and downscaled OCR.

Prints timings and detected line counts only — never recognised text.
"""

from __future__ import annotations

import sys
import time
from pathlib import Path

import cv2

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from screen.capture import Capture
from screen.ocr import Ocr


def _time_ocr(ocr: Ocr, img) -> tuple[float, int]:
    t0 = time.perf_counter()
    lines = ocr.read(img)
    ms = (time.perf_counter() - t0) * 1000.0
    return ms, len(lines)


def main() -> None:
    cap = Capture()
    ocr = Ocr()

    try:
        frame = cap.grab()
        h, w = frame.shape[:2]
        print(f"Captured primary monitor: {w}x{h} (physical pixels)")

        print("\nFull-screen OCR (5 runs):")
        full_times: list[float] = []
        for i in range(1, 6):
            ms, count = _time_ocr(ocr, frame)
            full_times.append(ms)
            print(f"  run {i}: {ms:7.1f} ms | lines={count}")

        avg_full = sum(full_times) / len(full_times)
        print(f"  avg:   {avg_full:7.1f} ms")

        cw, ch = min(640, w), min(360, h)
        cx, cy = (w - cw) // 2, (h - ch) // 2
        crop = frame[cy : cy + ch, cx : cx + cw]
        ms, count = _time_ocr(ocr, crop)
        print(f"\nCenter crop {cw}x{ch}: {ms:7.1f} ms | lines={count}")

        print("\nDownscale factors (full screen):")
        for factor in (1.0, 0.75, 0.5):
            if factor == 1.0:
                scaled = frame
            else:
                sw = max(1, int(round(w * factor)))
                sh = max(1, int(round(h * factor)))
                scaled = cv2.resize(frame, (sw, sh), interpolation=cv2.INTER_AREA)
            ms, count = _time_ocr(ocr, scaled)
            print(f"  scale {factor:.2f} ({scaled.shape[1]}x{scaled.shape[0]}): {ms:7.1f} ms | lines={count}")

        if avg_full > 2000.0:
            print("\nNote: full-screen OCR avg > 2000 ms; rely on changed-region OCR + downscaling.")
        else:
            print("\nNote: full-screen OCR avg <= 2000 ms.")
    finally:
        cap.close()


if __name__ == "__main__":
    main()
