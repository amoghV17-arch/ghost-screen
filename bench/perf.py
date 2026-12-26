"""J3 performance benchmark for GhostScreen.

Reports median and worst (max) of N runs (default 20) for:
  - face detection ms
  - full-screen OCR ms
  - changed-region OCR ms (640x360 crop)
  - classify ms (rules + context + semantic, fresh cache each run)
  - cover_rects ms (strict mode)
Plus idle and covered CPU/RAM samples over --sample-seconds (default 60 s).

Prints a Markdown table with CPU model and screen resolution.
Never prints recognised text or saves screenshots.
"""

from __future__ import annotations

import argparse
import platform
import statistics
import sys
import time
from pathlib import Path

import cv2
import numpy as np
import psutil

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from core.contracts import Rect, ScanResult
from core.cover import cover_rects
from core.threat import ThreatState
from intel.classify import classify
from intel.semantic import SemanticClassifier
from screen.capture import Capture
from screen.ocr import Ocr


def _cpu_model() -> str:
    try:
        import winreg

        key = winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE,
            r"HARDWARE\DESCRIPTION\System\CentralProcessor\0",
        )
        name, _ = winreg.QueryValueEx(key, "ProcessorNameString")
        winreg.CloseKey(key)
        return str(name).strip()
    except Exception:
        return platform.processor() or "unknown"


def _bench_ms(fn, runs: int) -> tuple[float, float]:
    times: list[float] = []
    for _ in range(runs):
        t0 = time.perf_counter()
        fn()
        times.append((time.perf_counter() - t0) * 1000.0)
    return statistics.median(times), max(times)


def _sample_cpu_ram(proc: psutil.Process, seconds: float, work_fn) -> tuple[float, float, float]:
    """Return (avg_cpu_pct, max_cpu_pct, avg_ram_mb) over seconds while calling work_fn at ~30 Hz."""
    cpu_samples: list[float] = []
    ram_samples: list[float] = []
    proc.cpu_percent(interval=None)
    end = time.monotonic() + seconds
    next_sys = time.monotonic() + 1.0

    while time.monotonic() < end:
        tick_start = time.monotonic()
        work_fn()
        now = time.monotonic()
        if now >= next_sys:
            cpu_samples.append(proc.cpu_percent(interval=None))
            ram_samples.append(proc.memory_info().rss / (1024.0 * 1024.0))
            next_sys = now + 1.0
        elapsed = time.monotonic() - tick_start
        sleep_s = max(0.0, (1.0 / 30.0) - elapsed)
        if sleep_s > 0.0:
            time.sleep(sleep_s)

    if not cpu_samples:
        cpu_samples.append(proc.cpu_percent(interval=None))
        ram_samples.append(proc.memory_info().rss / (1024.0 * 1024.0))

    return (
        sum(cpu_samples) / len(cpu_samples),
        max(cpu_samples),
        sum(ram_samples) / len(ram_samples),
    )


def _make_face_frame(camera_index: int = 0) -> tuple[np.ndarray, str]:
    cap = cv2.VideoCapture(camera_index, cv2.CAP_DSHOW)
    try:
        if cap.isOpened():
            ok, frame = cap.read()
            if ok and frame is not None:
                h, w = frame.shape[:2]
                resized = cv2.resize(frame, (640, max(1, round(h * 640 / w))))
                return resized, "webcam"
    finally:
        cap.release()
    # Deterministic fallback when webcam is unavailable.
    return np.zeros((480, 640, 3), dtype=np.uint8), "synthetic-640x480"


def main() -> None:
    parser = argparse.ArgumentParser(description="GhostScreen J3 performance benchmark")
    parser.add_argument("--runs", type=int, default=20, help="Number of runs per stage")
    parser.add_argument(
        "--sample-seconds",
        type=float,
        default=60.0,
        help="Duration for each CPU/RAM sample (idle and covered)",
    )
    args = parser.parse_args()

    runs = max(1, args.runs)
    sample_s = max(1.0, args.sample_seconds)
    cpu_name = _cpu_model()
    proc = psutil.Process()

    cap = Capture()
    try:
        frame = cap.grab()
    finally:
        cap.close()
    h, w = frame.shape[:2]
    screen_rect = Rect(0, 0, w, h)
    cw, ch = min(640, w), min(360, h)
    cx, cy = (w - cw) // 2, (h - ch) // 2
    crop = frame[cy : cy + ch, cx : cx + cw]

    # 1. Face detection (YuNet)
    model_path = ROOT / "models" / "yunet.onnx"
    face_frame, face_src = _make_face_frame()
    if model_path.exists():
        detector = cv2.FaceDetectorYN.create(str(model_path), "", (face_frame.shape[1], face_frame.shape[0]), 0.6)
        face_med, face_max = _bench_ms(lambda: detector.detect(face_frame), runs)
    else:
        face_med, face_max = float("nan"), float("nan")
        face_src = "missing models/yunet.onnx"

    # 2 & 3. OCR (full-screen and 640x360 crop)
    ocr = Ocr()
    lines_cache = ocr.read(frame)
    full_med, full_max = _bench_ms(lambda: ocr.read(frame), runs)
    crop_med, crop_max = _bench_ms(lambda: ocr.read(crop, origin=(cx, cy)), runs)

    # 4. Classify (rules + context + semantic, fresh cache each run)
    sem = SemanticClassifier(local_files_only=True)
    sem._ensure_loaded()

    def _run_classify():
        sem._cache.clear()
        return classify(lines_cache, semantic=sem)

    classified = _run_classify()
    cls_med, cls_max = _bench_ms(_run_classify, runs)

    # 5. cover_rects (strict mode)
    safe_rects = tuple(r for r, label, _c in classified if label == "safe")
    sens_rects = tuple(r for r, label, _c in classified if label == "sensitive")
    scan = ScanResult(ts=time.monotonic(), safe=safe_rects, sensitive=sens_rects, stale=(), ok=True)
    cov_med, cov_max = _bench_ms(
        lambda: cover_rects(ThreatState.THREAT, scan, screen_rect, strict=True, now=scan.ts),
        runs,
    )

    # 6. Idle & covered CPU/RAM samples (30 Hz loop)
    idle_cpu_avg, idle_cpu_max, idle_ram_mb = _sample_cpu_ram(
        proc,
        sample_s,
        lambda: cover_rects(ThreatState.SAFE, scan, screen_rect, strict=True, now=scan.ts),
    )
    cov_cpu_avg, cov_cpu_max, cov_ram_mb = _sample_cpu_ram(
        proc,
        sample_s,
        lambda: cover_rects(ThreatState.THREAT, scan, screen_rect, strict=True, now=scan.ts),
    )

    print(f"CPU: {cpu_name}")
    print(f"Screen: {w}x{h} (physical pixels)")
    print(f"Runs: {runs} | Sample duration: {sample_s:.0f}s each | Face input: {face_src} | OCR lines: {len(lines_cache)}")
    print(f"Semantic model available: {sem.available}")
    print()
    print("| Metric | Median (ms) | Worst (ms) |")
    print("| --- | ---: | ---: |")
    print(f"| Face detection (YuNet) | {face_med:.2f} | {face_max:.2f} |")
    print(f"| Full-screen OCR ({w}x{h}) | {full_med:.2f} | {full_max:.2f} |")
    print(f"| Changed-region OCR ({cw}x{ch}) | {crop_med:.2f} | {crop_max:.2f} |")
    print(f"| Classify (rules + semantic) | {cls_med:.2f} | {cls_max:.2f} |")
    print(f"| cover_rects (strict) | {cov_med:.4f} | {cov_max:.4f} |")
    print()
    print(f"| State ({sample_s:.0f}s @ 30 Hz) | Avg CPU (%) | Peak CPU (%) | Avg RAM (MB) |")
    print("| --- | ---: | ---: | ---: |")
    print(f"| Idle (SAFE) | {idle_cpu_avg:.1f} | {idle_cpu_max:.1f} | {idle_ram_mb:.1f} |")
    print(f"| Covered (THREAT) | {cov_cpu_avg:.1f} | {cov_cpu_max:.1f} | {cov_ram_mb:.1f} |")


if __name__ == "__main__":
    main()
