import math

from PySide6.QtCore import QRect, Qt
from PySide6.QtGui import QColor, QPainter, QRegion
from PySide6.QtWidgets import QApplication, QWidget

from core.contracts import Rect


def logical_rect(rect: Rect, ratio: float) -> QRect:
    left = math.floor(rect.x / ratio)
    top = math.floor(rect.y / ratio)
    right = math.ceil((rect.x + rect.w) / ratio)
    bottom = math.ceil((rect.y + rect.h) / ratio)
    return QRect(left, top, right - left, bottom - top)


class Overlay(QWidget):
    def __init__(self):
        super().__init__(None, Qt.WindowType.FramelessWindowHint | Qt.WindowType.WindowStaysOnTopHint
                         | Qt.WindowType.Tool | Qt.WindowType.WindowDoesNotAcceptFocus)
        self.setAttribute(Qt.WidgetAttribute.WA_ShowWithoutActivating)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setGeometry(QApplication.primaryScreen().geometry())

    def cover_all(self):
        self.setMask(QRegion(self.rect()))
        self.show()

    def set_cover(self, rects: list[Rect]):
        if not rects:
            self.hide()
            return
        screen = QApplication.primaryScreen()
        target_geo = screen.geometry()
        if self.geometry() != target_geo:
            self.setGeometry(target_geo)
        region = QRegion()
        for rect in rects:
            if rect.w > 0 and rect.h > 0:
                region = region.united(QRegion(logical_rect(rect, screen.devicePixelRatio())))
        if region.isEmpty():
            self.hide()
            return
        self.setMask(region)
        self.show()

    def paintEvent(self, event):
        painter = QPainter(self)
        painter.fillRect(self.rect(), QColor(25, 27, 32))
        painter.setPen(QColor(230, 230, 230))
        painter.drawText(12, 24, "Protected by GhostScreen")
