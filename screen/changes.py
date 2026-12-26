from __future__ import annotations

from collections import deque
from typing import Iterable

import numpy as np

from core.contracts import Rect


def rects_intersect(a: Rect, b: Rect) -> bool:
    """Return True if two axis-aligned Rects overlap (positive area)."""
    return (
        a.x < b.x + b.w
        and a.x + a.w > b.x
        and a.y < b.y + b.h
        and a.y + a.h > b.y
    )


def rects_touch_or_overlap(a: Rect, b: Rect) -> bool:
    """Return True if two axis-aligned Rects overlap or share an edge/corner."""
    return (
        a.x <= b.x + b.w
        and a.x + a.w >= b.x
        and a.y <= b.y + b.h
        and a.y + a.h >= b.y
    )


def union_rect(rects: Iterable[Rect]) -> Rect | None:
    """Return the bounding Rect enclosing all given Rects, or None if empty."""
    items = list(rects)
    if not items:
        return None
    x0 = min(r.x for r in items)
    y0 = min(r.y for r in items)
    x1 = max(r.x + r.w for r in items)
    y1 = max(r.y + r.h for r in items)
    return Rect(x=x0, y=y0, w=x1 - x0, h=y1 - y0)


def merge_rects(rects: Iterable[Rect]) -> list[Rect]:
    """Merge overlapping or touching Rects into larger disjoint bounding boxes."""
    merged = list(rects)
    if len(merged) <= 1:
        return merged

    changed = True
    while changed:
        changed = False
        out: list[Rect] = []
        used = [False] * len(merged)
        for i in range(len(merged)):
            if used[i]:
                continue
            cur = merged[i]
            used[i] = True
            for j in range(i + 1, len(merged)):
                if used[j]:
                    continue
                if rects_touch_or_overlap(cur, merged[j]):
                    cur = union_rect((cur, merged[j]))  # type: ignore[assignment]
                    used[j] = True
                    changed = True
            out.append(cur)
        merged = out
    return merged


def _to_gray(frame: np.ndarray) -> np.ndarray:
    if frame.ndim == 2:
        return frame.astype(np.uint8, copy=False)
    b = frame[:, :, 0].astype(np.uint16)
    g = frame[:, :, 1].astype(np.uint16)
    r = frame[:, :, 2].astype(np.uint16)
    return ((b * 29 + g * 150 + r * 77) >> 8).astype(np.uint8)


class ChangeDetector:
    """Detects changed 64x64 tiles between consecutive frames and merges them."""

    def __init__(
        self,
        tile_size: int = 64,
        pixel_threshold: int = 0,
        min_changed_ratio: float = 0.0,
    ) -> None:
        self.tile_size = tile_size
        self.pixel_threshold = pixel_threshold
        self.min_changed_ratio = min_changed_ratio
        self._prev: np.ndarray | None = None

    def reset(self) -> None:
        """Forget the previous frame so the next detect() treats all tiles as new."""
        self._prev = None

    def changed_tiles_between(
        self,
        prev_frame: np.ndarray,
        curr_frame: np.ndarray,
        ignore: Iterable[Rect] = (),
        origin: tuple[int, int] = (0, 0),
    ) -> list[Rect]:
        """Compare two frames directly and return merged Rects of changed tiles."""
        prev_gray = _to_gray(prev_frame)
        curr_gray = _to_gray(curr_frame)
        ox, oy = origin
        h, w = curr_gray.shape
        if prev_gray.shape != curr_gray.shape:
            return [Rect(x=ox, y=oy, w=w, h=h)]

        if self.pixel_threshold == 0 and prev_frame.shape == curr_frame.shape:
            diff = curr_frame != prev_frame
            if diff.ndim == 3:
                diff = np.any(diff, axis=2)
        else:
            diff = np.abs(curr_gray.astype(np.int16) - prev_gray.astype(np.int16)) > self.pixel_threshold

        for rect in ignore:
            rx0 = max(0, rect.x - ox)
            ry0 = max(0, rect.y - oy)
            rx1 = min(w, rect.x + rect.w - ox)
            ry1 = min(h, rect.y + rect.h - oy)
            if rx1 > rx0 and ry1 > ry0:
                diff[ry0:ry1, rx0:rx1] = False

        ts = self.tile_size
        rows = (h + ts - 1) // ts
        cols = (w + ts - 1) // ts
        changed: set[tuple[int, int]] = set()

        for r in range(rows):
            y0 = r * ts
            y1 = min(h, y0 + ts)
            for c in range(cols):
                x0 = c * ts
                x1 = min(w, x0 + ts)
                tile = diff[y0:y1, x0:x1]
                if tile.size == 0:
                    continue
                count = int(np.count_nonzero(tile))
                if count and (count / tile.size) >= self.min_changed_ratio:
                    changed.add((r, c))

        if not changed:
            return []

        return self._group_tiles(changed, h, w, origin=origin)

    def _group_tiles(
        self,
        changed: set[tuple[int, int]],
        h: int,
        w: int,
        origin: tuple[int, int] = (0, 0),
    ) -> list[Rect]:
        ts = self.tile_size
        ox, oy = origin
        visited: set[tuple[int, int]] = set()
        boxes: list[Rect] = []

        for start in changed:
            if start in visited:
                continue
            q = deque([start])
            visited.add(start)
            min_r = max_r = start[0]
            min_c = max_c = start[1]
            while q:
                cr, cc = q.popleft()
                if cr < min_r:
                    min_r = cr
                if cr > max_r:
                    max_r = cr
                if cc < min_c:
                    min_c = cc
                if cc > max_c:
                    max_c = cc
                for dr, dc in ((-1, 0), (1, 0), (0, -1), (0, 1)):
                    nxt = (cr + dr, cc + dc)
                    if nxt in changed and nxt not in visited:
                        visited.add(nxt)
                        q.append(nxt)

            x0 = ox + min_c * ts
            y0 = oy + min_r * ts
            x1 = ox + min(w, (max_c + 1) * ts)
            y1 = oy + min(h, (max_r + 1) * ts)
            boxes.append(Rect(x=x0, y=y0, w=x1 - x0, h=y1 - y0))

        return merge_rects(boxes)

    def detect(self, frame: np.ndarray, ignore: Iterable[Rect] = ()) -> list[Rect]:
        """Compare frame against the previous frame and return merged changed Rects."""
        h, w = frame.shape[:2]
        if self._prev is None or self._prev.shape != frame.shape:
            self._prev = frame.copy()
            return [Rect(x=0, y=0, w=w, h=h)]

        boxes = self.changed_tiles_between(self._prev, frame, ignore=ignore)
        self._prev = frame.copy()
        return boxes
