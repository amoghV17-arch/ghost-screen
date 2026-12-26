from __future__ import annotations

import ctypes
import threading
from typing import TYPE_CHECKING

import mss
import numpy as np

if TYPE_CHECKING:
    from mss.base import MSSBase


def _enable_dpi_awareness() -> None:
    """Make process per-monitor DPI aware so mss returns physical pixels."""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)
    except (AttributeError, OSError):
        pass


_enable_dpi_awareness()


class Capture:
    """Captures the primary monitor in physical pixels as a BGR numpy array."""

    def __init__(self) -> None:
        self._local = threading.local()

    def _get_sct(self) -> MSSBase:
        sct = getattr(self._local, "sct", None)
        if sct is None:
            sct = mss.mss()
            self._local.sct = sct
        return sct

    def grab(self) -> np.ndarray:
        """Grab the primary monitor and return a contiguous HxWx3 BGR array."""
        sct = self._get_sct()
        monitor = sct.monitors[1]
        shot = sct.grab(monitor)
        bgra = np.asarray(shot)
        return np.ascontiguousarray(bgra[:, :, :3])

    def close(self) -> None:
        """Close the mss instance created on the current thread, if any."""
        sct = getattr(self._local, "sct", None)
        if sct is not None:
            sct.close()
            self._local.sct = None
