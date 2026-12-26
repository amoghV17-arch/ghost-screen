import sys
import threading
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import cv2
import numpy as np
from core.threat import ThreatMachine
from vision.camera import CameraThread


def main():
    lock = threading.Lock()
    latest = {"face": None, "frame": None, "boxes": None}
    def on_face(face):
        with lock:
            latest["face"] = face
    def on_debug(frame, boxes):
        with lock:
            latest["frame"], latest["boxes"] = frame, boxes
    camera = CameraThread(on_face, on_debug=on_debug)
    machine = ThreatMachine()
    camera.start()
    try:
        while True:
            with lock:
                face, frame, boxes = latest["face"], latest["frame"], latest["boxes"]
            state = machine.update(face, time.monotonic())
            image = frame.copy() if frame is not None else np.zeros((480, 640, 3), dtype=np.uint8)
            if boxes is not None:
                for box in boxes:
                    x, y, w, h = map(int, box[:4])
                    cv2.rectangle(image, (x, y), (x+w, y+h), (0, 255, 0), 2)
            cv2.putText(image, state.value, (10, 30), cv2.FONT_HERSHEY_SIMPLEX, 0.8, (0, 255, 0), 2)
            cv2.imshow("GhostScreen camera debug (Q to quit)", image)
            if cv2.waitKey(20) & 0xFF == ord('q'):
                break
    finally:
        camera.stop()
        camera.join(timeout=3)
        cv2.destroyAllWindows()


if __name__ == "__main__":
    main()
