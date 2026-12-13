"""框选就能问：只有用户按快捷键（默认 Ctrl+Alt+Q）或点菜单时才截屏，平时不截。
先截下鼠标所在那块屏幕，盖一层半透明遮罩，用户拖一个框，松手后把框里那块存成图片交给回调；Esc 取消。
全局快捷键用 Windows 的 RegisterHotKey（其他系统暂时只能从菜单进）。"""
import sys, time
from cuddlepuff.i18n import t
from pathlib import Path

HOTKEY_ID = 0xC0DE
MOD_ALT, MOD_CONTROL, MOD_NOREPEAT = 0x1, 0x2, 0x4000


def shots_dir():
    import os
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    d = Path(base) / "Cuddlepuff" / "shots"; d.mkdir(parents=True, exist_ok=True)
    return d


def start(on_image):
    """截屏并弹出框选层；选好后 on_image(图片路径)。"""
    from PySide6.QtCore import Qt, QRect, QPoint
    from PySide6.QtGui import QGuiApplication, QCursor, QPainter, QColor, QPen
    from PySide6.QtWidgets import QWidget

    screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
    shot = screen.grabWindow(0)               # 只在这一刻截一次
    geo = screen.geometry()

    class Overlay(QWidget):
        def __init__(self):
            super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
            self.setGeometry(geo); self.setCursor(Qt.CrossCursor)
            self.a = self.b = None

        def paintEvent(self, _):
            p = QPainter(self); p.drawPixmap(self.rect(), shot)
            p.fillRect(self.rect(), QColor(0, 0, 0, 90))
            if self.a and self.b:
                r = QRect(self.a, self.b).normalized()
                p.drawPixmap(r, shot, QRect(r.topLeft() * shot.devicePixelRatio(), r.size() * shot.devicePixelRatio()))
                p.setPen(QPen(QColor("#ff7a59"), 2)); p.drawRect(r)
            p.setPen(QColor("white")); p.drawText(20, 30, t("snip.hint"))

        def mousePressEvent(self, e):
            self.a = self.b = e.position().toPoint(); self.update()

        def mouseMoveEvent(self, e):
            self.b = e.position().toPoint(); self.update()

        def mouseReleaseEvent(self, e):
            r = QRect(self.a, e.position().toPoint()).normalized()
            self.close()
            if r.width() < 8 or r.height() < 8:
                return
            k = shot.devicePixelRatio()
            crop = shot.copy(QRect(int(r.x() * k), int(r.y() * k), int(r.width() * k), int(r.height() * k)))
            path = shots_dir() / f"shot_{int(time.time())}.png"
            crop.save(str(path)); on_image(str(path))

        def keyPressEvent(self, e):
            if e.key() == Qt.Key_Escape:
                self.close()

    ov = Overlay(); ov.show(); ov.activateWindow(); ov.raise_()
    start._keep = ov       # 保持引用，免得被回收


def register_hotkey(app, on_hotkey):
    """注册全局快捷键 Ctrl+Alt+Q（Windows）。成功返回 True。"""
    if sys.platform != "win32":
        return False
    import ctypes
    from ctypes import wintypes
    from PySide6.QtCore import QAbstractNativeEventFilter
    if not ctypes.windll.user32.RegisterHotKey(None, HOTKEY_ID, MOD_CONTROL | MOD_ALT | MOD_NOREPEAT, ord("Q")):
        return False

    class F(QAbstractNativeEventFilter):
        def nativeEventFilter(self, etype, msg):
            if etype == b"windows_generic_MSG":
                m = wintypes.MSG.from_address(int(msg))
                if m.message == 0x0312 and m.wParam == HOTKEY_ID:   # WM_HOTKEY
                    on_hotkey()
                    return True, 0
            return False, 0

    register_hotkey._filter = F(); app.installNativeEventFilter(register_hotkey._filter)
    return True
