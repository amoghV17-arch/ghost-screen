import time

from core.contracts import Rect
from core.threat import ThreatState


def _intersect(a, b):
    x, y = max(a.x, b.x), max(a.y, b.y)
    right, bottom = min(a.x + a.w, b.x + b.w), min(a.y + a.h, b.y + b.h)
    return Rect(x, y, right - x, bottom - y) if right > x and bottom > y else None


def _subtract(a, hole):
    overlap = _intersect(a, hole)
    if overlap is None:
        return [a]
    x, y, right, bottom = overlap.x, overlap.y, overlap.x + overlap.w, overlap.y + overlap.h
    pieces = [Rect(a.x, a.y, a.w, y - a.y), Rect(a.x, bottom, a.w, a.y + a.h - bottom),
              Rect(a.x, y, x - a.x, overlap.h), Rect(right, y, a.x + a.w - right, overlap.h)]
    return [r for r in pieces if r.w > 0 and r.h > 0]


def cover_rects(state, scan, screen: Rect, strict: bool, *, now=None) -> list[Rect]:
    if state == ThreatState.SAFE:
        return []
    if state in (ThreatState.PANIC, ThreatState.DEGRADED):
        return [screen]
    now = time.monotonic() if now is None else now
    if state not in (ThreatState.THREAT, ThreatState.RECOVERY) or scan is None or not scan.ok or now - scan.ts > 3 or scan.ts > now:
        return [screen]
    if strict:
        cover = [screen]
        for rect in scan.safe:
            hole = Rect(rect.x + 2, rect.y + 2, rect.w - 4, rect.h - 4)
            if hole.w > 0 and hole.h > 0:
                cover = [piece for area in cover for piece in _subtract(area, hole)]
        additions = (*scan.sensitive, *scan.stale)
    else:
        cover = []
        additions = tuple(Rect(r.x - 8, r.y - 8, r.w + 16, r.h + 16) for r in scan.sensitive) + scan.stale
    cover.extend(r for item in additions if (r := _intersect(item, screen)) is not None)
    return cover
