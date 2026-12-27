from __future__ import annotations

import math
from typing import Any, Iterable

from core.contracts import Rect


def box_to_rect(box: Iterable[Iterable[float]], origin: tuple[int, int] = (0, 0)) -> Rect:
    """Convert a 4-point polygon box into an axis-aligned Rect offset by origin."""
    ox, oy = origin
    xs: list[float] = []
    ys: list[float] = []
    for point in box:
        xs.append(float(point[0]))
        ys.append(float(point[1]))

    x0 = math.floor(min(xs)) + ox
    y0 = math.floor(min(ys)) + oy
    x1 = math.ceil(max(xs)) + ox
    y1 = math.ceil(max(ys)) + oy
    return Rect(x=x0, y=y0, w=max(0, x1 - x0), h=max(0, y1 - y0))


def parse_result(
    result: Any,
    origin: tuple[int, int] = (0, 0),
) -> list[tuple[Rect, str, float]]:
    """Parse RapidOCR output into (Rect, text, confidence) tuples."""
    if not result:
        return []

    items: list[tuple[Rect, str, float]] = []
    for entry in result:
        box, text, score = entry
        rect = box_to_rect(box, origin=origin)
        items.append((rect, str(text), float(score)))
    return items


class Ocr:
    """Local OCR wrapper around rapidocr_onnxruntime.RapidOCR."""

    def __init__(self, engine: Any | None = None) -> None:
        if engine is None:
            from rapidocr_onnxruntime import RapidOCR

            # Avoid oversubscribing the CPU and starving camera/UI threads.
            # Crops are already screen-resolution; avoid enlarging their short
            # side to 736 pixels, which makes small rescans unnecessarily slow.
            engine = RapidOCR(intra_op_num_threads=2, inter_op_num_threads=1,
                              det_limit_type="max")
        self._engine = engine

    def read(self, img: Any, origin: tuple[int, int] = (0, 0)) -> list[tuple[Rect, str, float]]:
        """Run OCR on a BGR image and return (Rect, text, conf) in screen coordinates."""
        result, _elapse = self._engine(img)
        return parse_result(result, origin=origin)
