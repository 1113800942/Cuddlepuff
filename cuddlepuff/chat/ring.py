"""头像外面那一圈：记忆进度条（2026-12-16 用户定）。从顶上顺时针涨；快满变橙，满了变红。只画，不认识总线。"""
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QColor, QPainter, QPen
from PySide6.QtWidgets import QWidget

OK, WARN, FULL = "#14b8a6", "#f59e0b", "#dc2626"     # 青绿 / 橙 / 红
WARN_AT, FULL_AT = 80, 95
WIDTH = 4


def color_of(percent):
    return FULL if percent >= FULL_AT else WARN if percent >= WARN_AT else OK


class Ring(QWidget):
    def __init__(self, parent, percent=0):
        super().__init__(parent)
        self.setAttribute(Qt.WA_TransparentForMouseEvents)      # 点击、右键照样落到头像上
        self.setGeometry(0, 0, parent.width(), parent.height())
        self.percent = percent

    def set(self, percent):
        self.percent = max(0, min(100, int(percent)))
        self.update()

    def paintEvent(self, _):
        p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
        m = WIDTH / 2 + 0.5
        box = QRectF(m, m, self.width() - 2 * m, self.height() - 2 * m)
        c = QColor(color_of(self.percent)); bg = QColor(c); bg.setAlpha(55)
        p.setPen(QPen(bg, WIDTH)); p.drawEllipse(box)                         # 底圈：淡淡的一整圈
        if self.percent > 0:
            p.setPen(QPen(c, WIDTH, Qt.SolidLine, Qt.RoundCap))
            p.drawArc(box, 90 * 16, -round(self.percent * 3.6 * 16))
        p.end()
