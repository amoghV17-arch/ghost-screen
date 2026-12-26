from dataclasses import dataclass, field

@dataclass(frozen=True)
class Rect:            # physical pixels, primary monitor, origin top-left
    x: int
    y: int
    w: int
    h: int

@dataclass(frozen=True)
class FaceState:
    ts: float          # time.monotonic()
    count: int
    healthy: bool      # False if the camera read failed

@dataclass(frozen=True)
class ScanResult:
    ts: float
    safe: tuple[Rect, ...] = ()
    sensitive: tuple[Rect, ...] = ()
    stale: tuple[Rect, ...] = ()     # changed, not yet rescanned
    categories: dict = field(default_factory=dict)  # name -> count, no text
    ocr_ms: float = 0.0
    ok: bool = True

# Camera thread calls on_face(FaceState).
# Scanner thread calls on_scan(ScanResult).
# Both callbacks only store the latest value. The Qt timer reads it.
