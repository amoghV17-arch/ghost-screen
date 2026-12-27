from __future__ import annotations

import math
import time

import psutil
from PySide6.QtCore import Qt
from PySide6.QtWidgets import QApplication, QLabel, QVBoxLayout, QWidget

from core.contracts import Rect

STATE_COLORS: dict[str, str] = {
    "SAFE": "#16a34a",
    "THREAT": "#dc2626",
    "RECOVERY": "#d97706",
    "DEGRADED": "#ea580c",
    "PANIC": "#991b1b",
    "PAUSED": "#6b7280",
}


def format_categories(categories: dict[str, int] | None) -> str:
    """Format category counts only (never text) for the status panel."""
    if not categories:
        return "none"
    items = sorted(
        ((str(k), int(v)) for k, v in categories.items() if v),
        key=lambda kv: (-kv[1], kv[0]),
    )
    if not items:
        return "none"
    return ", ".join(f"{name}:{count}" for name, count in items[:4])


def to_physical_rect(x: int, y: int, w: int, h: int, ratio: float) -> Rect:
    """Convert logical Qt window geometry to physical pixels."""
    left = math.floor(x * ratio)
    top = math.floor(y * ratio)
    right = math.ceil((x + w) * ratio)
    bottom = math.ceil((y + h) * ratio)
    return Rect(x=left, y=top, w=max(0, right - left), h=max(0, bottom - top))


class StatusWindow(QWidget):
    """Compact always-on-top status panel showing counts and timings only."""

    def __init__(self) -> None:
        super().__init__(
            None,
            Qt.WindowType.FramelessWindowHint
            | Qt.WindowType.WindowStaysOnTopHint
            | Qt.WindowType.Tool
            | Qt.WindowType.WindowDoesNotAcceptFocus,
        )
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedWidth(250)
        self.setStyleSheet(
            "QWidget { background: #111827; color: #f3f4f6; "
            "border: 1px solid #374151; border-radius: 6px; "
            "font-family: 'Segoe UI', sans-serif; font-size: 11px; }"
            "QLabel { border: none; padding: 1px 0px; }"
        )

        self._proc = psutil.Process()
        self._proc.cpu_percent(interval=None)
        self._last_sys_ts = 0.0
        self._cpu_pct = 0.0
        self._ram_mb = 0.0

        layout = QVBoxLayout(self)
        layout.setContentsMargins(10, 8, 10, 8)
        layout.setSpacing(2)

        self._state_label = QLabel("● SAFE")
        self._state_label.setStyleSheet(
            f"font-size: 13px; font-weight: 700; color: {STATE_COLORS['SAFE']};"
        )
        self._meta_label = QLabel("Faces: 0 | Mode: strict")
        self._counts_label = QLabel("Safe: 0 | Sensitive: 0")
        self._cats_label = QLabel("Categories: none")
        self._cats_label.setWordWrap(True)
        self._timing_label = QLabel("OCR: 0 ms | Face→UI: -")
        self._sys_label = QLabel("CPU: 0.0% | RAM: 0 MB")
        self._local_label = QLabel("Processing: on this device")
        self._local_label.setStyleSheet("color: #9ca3af; font-size: 10px;")

        for w in (
            self._state_label,
            self._meta_label,
            self._counts_label,
            self._cats_label,
            self._timing_label,
            self._sys_label,
            self._local_label,
        ):
            layout.addWidget(w)

        self.adjustSize()
        self._place_bottom_right()

    def _place_bottom_right(self) -> None:
        screen = QApplication.primaryScreen()
        if screen is None:
            return
        avail = screen.availableGeometry()
        x = avail.x() + avail.width() - self.width() - 12
        y = avail.y() + avail.height() - self.height() - 12
        self.move(x, y)

    def physical_rect(self) -> Rect:
        """Return this window's geometry in physical pixels."""
        screen = QApplication.primaryScreen()
        ratio = screen.devicePixelRatio() if screen is not None else 1.0
        g = self.frameGeometry()
        return to_physical_rect(g.x(), g.y(), g.width(), g.height(), ratio)

    def update_status(
        self,
        *,
        state: str,
        face_count: int,
        mode: str,
        safe_count: int,
        sensitive_count: int,
        categories: dict[str, int] | None,
        ocr_ms: float,
        activation_ms: float | None,
        now: float | None = None,
        scanning: bool = False,
        mask_metrics: tuple[int, int, bool] | None = None,
    ) -> None:
        """Update displayed metrics (counts, categories, timings only — never text)."""
        ts = time.monotonic() if now is None else now
        color = STATE_COLORS.get(state, "#e5e7eb")
        self._state_label.setText(f"● {state}")
        self._state_label.setStyleSheet(
            f"font-size: 13px; font-weight: 700; color: {color};"
        )
        self._meta_label.setText(f"Faces: {face_count} | Mode: {mode}")
        self._counts_label.setText(f"Safe: {safe_count} | Sensitive: {sensitive_count}" if mask_metrics is None
                                   else f"Masked regions: {mask_metrics[0]}")
        self._cats_label.setText(f"Categories: {format_categories(categories)}")
        act_str = "-" if activation_ms is None else f"{activation_ms:.0f} ms"
        ocr_label = "scanning…" if scanning else f"{ocr_ms:.0f} ms"
        if mask_metrics is None:
            self._timing_label.setText(f"OCR: {ocr_label} | Face→UI: {act_str}")
        else:
            mask_time = 'applying…' if mask_metrics[2] else f'{mask_metrics[1]} ms'
            self._timing_label.setText(f"Masks: {mask_time} | Face→UI: {act_str}")

        if ts - self._last_sys_ts >= 1.0:
            self._last_sys_ts = ts
            self._cpu_pct = self._proc.cpu_percent(interval=None)
            self._ram_mb = self._proc.memory_info().rss / (1024 * 1024)
            self._sys_label.setText(f"CPU: {self._cpu_pct:.1f}% | RAM: {self._ram_mb:.0f} MB")
