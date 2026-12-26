import threading
import time
from pathlib import Path

import cv2

from core.contracts import FaceState


class CameraThread(threading.Thread):
    def __init__(self, on_face, model_path=None, camera_index=0, on_debug=None, pause_event=None):
        super().__init__(daemon=True)
        self.on_face = on_face
        self.on_debug = on_debug
        self.model_path = str(model_path or Path(__file__).resolve().parents[1] / "models" / "yunet.onnx")
        self.camera_index = camera_index
        self._stop_event = threading.Event()
        self._pause_event = pause_event or threading.Event()

    def stop(self):
        self._stop_event.set()

    def run(self):
        capture = None
        detector = None
        try:
            while not self._stop_event.is_set():
                if self._pause_event.is_set():
                    self._stop_event.wait(0.1)
                    continue
                start = time.monotonic()
                try:
                    if detector is None:
                        detector = cv2.FaceDetectorYN.create(self.model_path, "", (640, 480), 0.6)
                    if capture is None or not capture.isOpened():
                        if capture is not None:
                            capture.release()
                        capture = cv2.VideoCapture(self.camera_index, cv2.CAP_DSHOW)
                    ok, frame = capture.read() if capture.isOpened() else (False, None)
                    if not ok or frame is None:
                        if capture is not None:
                            capture.release()
                            capture = None
                        self.on_face(FaceState(time.monotonic(), 0, False))
                    else:
                        # A very dark image commonly means the lens is covered.
                        # Other obstructions cannot be detected reliably.
                        if frame.mean() < 3.0:
                            self.on_face(FaceState(time.monotonic(), 0, False))
                            if self.on_debug is not None:
                                self.on_debug(frame, None)
                            self._stop_event.wait(max(0, 1 / 12 - (time.monotonic() - start)))
                            continue
                        h, w = frame.shape[:2]
                        frame = cv2.resize(frame, (640, max(1, round(h * 640 / w))))
                        detector.setInputSize((frame.shape[1], frame.shape[0]))
                        _, faces = detector.detect(frame)
                        count = 0 if faces is None else len(faces)
                        self.on_face(FaceState(time.monotonic(), count, True))
                        if self.on_debug is not None:
                            self.on_debug(frame, faces)
                except (cv2.error, OSError):
                    self.on_face(FaceState(time.monotonic(), 0, False))
                self._stop_event.wait(max(0, 1 / 12 - (time.monotonic() - start)))
        finally:
            if capture is not None:
                capture.release()
