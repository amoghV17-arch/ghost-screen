import numpy as np

from vision import camera


def test_failed_read_retries_and_reports_faces(monkeypatch):
    states = []
    captures = []
    class Capture:
        def __init__(self, *args):
            captures.append(self)
            self.failed = len(captures) == 1
            self.released = False
        def isOpened(self):
            return True
        def read(self):
            return (False, None) if self.failed else (True, np.zeros((240, 320, 3), dtype=np.uint8))
        def release(self):
            self.released = True
    class Detector:
        def setInputSize(self, size):
            assert size == (640, 480)
        def detect(self, frame):
            return 1, np.zeros((2, 15))
    monkeypatch.setattr(camera.cv2, 'VideoCapture', Capture)
    monkeypatch.setattr(camera.cv2.FaceDetectorYN, 'create', lambda *args: Detector())
    def on_face(state):
        states.append(state)
        if len(states) == 2:
            worker.stop()
    worker = camera.CameraThread(on_face)
    worker.start()
    worker.join(3)
    assert not worker.is_alive()
    assert [(s.healthy, s.count) for s in states] == [(False, 0), (True, 2)]
    assert all(c.released for c in captures)
