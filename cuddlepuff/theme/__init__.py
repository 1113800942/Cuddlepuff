"""theme 公共部分：预制风格（配色）。所有窗口、气泡、对话框的颜色都从这里取，换风格当场生效。
三套：cream 奶油糖果、sea 海盐汽水、night 夜间软糖（和效果图一致）。新加一套只要在 THEMES 里加一项。"""
import re
from pathlib import Path

THEMES = {
    "cream": {"bg": "#FFF8F1", "side": "#FFEDE4", "card": "#FFFFFF", "field": "#FFFBF7", "line": "#F2CFC2",
              "chip": "#FFE3D9", "text": "#4A3230", "muted": "#7D5F5A", "accent_soft": "#FFD7CC",
              "accent": "#B5443D", "on_accent": "#FFFFFF", "shadow": "#A8423B",
              "blobs": ["#FFD7CC", "#FFE9B8", "#D9F0D4", "#E3DDF8"]},
    "sea":   {"bg": "#F2FBFC", "side": "#E0F4F6", "card": "#FFFFFF", "field": "#F7FDFD", "line": "#B9E2E6",
              "chip": "#D8F2F0", "text": "#1F3D44", "muted": "#4D6D73", "accent_soft": "#C7EEF0",
              "accent": "#1F7F86", "on_accent": "#FFFFFF", "shadow": "#16646A",
              "blobs": ["#C7EEF0", "#CFF5E3", "#FFF1C9", "#DCE6FF"]},
    "night": {"bg": "#2C2540", "side": "#352D4C", "card": "#40365B", "field": "#4A3F68", "line": "#5E5180",
              "chip": "#54477A", "text": "#F5F0FF", "muted": "#C9BEE3", "accent_soft": "#5B4B86",
              "accent": "#C9A7FF", "on_accent": "#271D3D", "shadow": "#8E6FD1",
              "blobs": ["#6A588F", "#5C6F9A", "#7A5E85", "#5E7D7A"]},
}
ORDER = ["cream", "sea", "night"]
FONT = "'Noto Sans SC', 'Microsoft YaHei UI', 'Segoe UI', 'PingFang SC', 'Segoe UI Emoji', 'Apple Color Emoji', sans-serif"   # 思源黑体随程序带（assets/fonts，OFL）
FONT_FILE = Path(__file__).resolve().parents[2] / "assets" / "fonts" / "NotoSansSC-VF.ttf"
BODY_WEIGHT = 500                 # 正文用中等粗细：比常规粗一点，看着不费劲（用户嫌常规太细）


def load_fonts(app=None):
    """程序启动时调用：把随程序带的思源黑体加载进来（只给本程序用，不装进系统），并设成全程序默认字体。
    文件丢了就用系统自带的微软雅黑 / 苹方，不会出错。"""
    from PySide6.QtGui import QFont, QFontDatabase
    ok = FONT_FILE.is_file() and QFontDatabase.addApplicationFont(str(FONT_FILE)) >= 0
    if app is not None:
        f = QFont("Noto Sans SC" if ok else "Microsoft YaHei UI")
        f.setWeight(QFont.Weight(BODY_WEIGHT)); app.setFont(f)
    return ok
_current = "cream"
_scale = 1.0                      # 全部窗口的文字大小倍数（设置里统一调；对话窗口 A−/A+ 也是调它）
SCALE_MIN, SCALE_MAX = 0.8, 2.5


def set_scale(z):
    global _scale
    _scale = round(min(SCALE_MAX, max(SCALE_MIN, float(z or 1.0))), 1)
    return _scale


def scale():
    return _scale


def _scaled(qss, z):
    if z == 1.0:
        return qss
    return re.sub(r"font-size:(\d+)px", lambda m: f"font-size:{round(int(m.group(1)) * z)}px", qss)


def set_theme(name):
    global _current
    _current = name if name in THEMES else "cream"
    return _current


def current():
    return _current


def colors(name=None):
    return THEMES.get(name or _current, THEMES["cream"])


def window_qss(name=None, scale=None):
    """设置窗口、问一句框等的整套样式：圆角卡片、圆润按钮和输入框。scale：字号放大倍数（对话窗口的 A－/A＋）。"""
    return _scaled(_window_qss(name), _scale if scale is None else scale)


def _window_qss(name=None):
    c = colors(name)
    return f"""
*{{font-family:{FONT};font-size:13px;font-weight:{BODY_WEIGHT};color:{c['text']}}}
#win{{background:{c['bg']};border:3px solid {c['line']};border-radius:26px}}
#titlebar{{border-bottom:2px dashed {c['line']}}}
#side{{background:{c['side']};border-bottom-left-radius:24px}}
QLabel{{background:transparent}}
QLabel#h1{{font-size:20px;font-weight:800}}
QLabel#h2{{font-size:15px;font-weight:800}}
QLabel#title{{font-size:17px;font-weight:800}}
QLabel#muted{{color:{c['muted']};font-size:12px}}
QLabel#chip{{background:{c['chip']};border-radius:9px;padding:2px 8px;font-size:11px;font-weight:700}}
QLabel#on{{background:{c['accent']};color:{c['on_accent']};border-radius:9px;padding:2px 8px;font-size:11px;font-weight:700}}
QLabel#avatar{{background:{c['accent_soft']};border:2px solid {c['accent']};border-radius:20px}}
QFrame#card{{background:{c['card']};border-radius:20px}}
QFrame#note{{background:{c['card']};border-radius:16px}}
QPushButton{{font-weight:700}}
QPushButton#tab{{text-align:left;padding:0 14px;min-height:44px;border:none;border-radius:16px;background:transparent;font-size:14px}}
QPushButton#tab:checked{{background:{c['card']};border-bottom:3px solid {c['line']}}}
QPushButton#tab:hover:!checked{{background:{c['chip']}}}
QPushButton#pcard{{background:{c['card']};border:3px solid transparent;border-radius:18px;text-align:left;padding:0}}
QPushButton#pcard:checked{{border:3px solid {c['accent']}}}
QPushButton#cardx{{background:transparent;color:{c['muted']};border:none;border-radius:12px;font-size:16px;font-weight:700;padding:0}}
QPushButton#cardx:hover{{background:{c['chip']};color:{c['accent']}}}
QPushButton#pghost{{background:transparent;border:2px dashed {c['line']};border-radius:18px;text-align:left;padding:0}}
QPushButton#pghost:hover{{border:2px dashed {c['accent']}}}
QPushButton#pcard:hover:!checked{{border:3px solid {c['line']}}}
QPushButton#pcard[off="true"]{{background:{c['side']}}}
QLabel#cardoff{{color:{c['accent']};font-weight:700}}
QPushButton#theme{{background:{c['card']};border:3px solid transparent;border-radius:18px;padding:0}}
QPushButton#theme:checked{{border:3px solid {c['accent']}}}
QPushButton#seg_l,QPushButton#seg_r{{background:{c['chip']};border:none;padding:8px 22px;font-size:13px}}
QPushButton#seg_l{{border-top-left-radius:16px;border-bottom-left-radius:16px}}
QPushButton#seg_r{{border-top-right-radius:16px;border-bottom-right-radius:16px}}
QPushButton#seg_l:checked,QPushButton#seg_r:checked{{background:{c['accent']};color:{c['on_accent']}}}
QPushButton#seg_l:disabled,QPushButton#seg_r:disabled{{color:{c['line']}}}
QPushButton#primary{{background:{c['accent']};color:{c['on_accent']};border:none;border-radius:16px;padding:10px 28px;font-size:14px;font-weight:800}}
QPushButton#primary:hover{{background:{c['shadow']}}}
QPushButton#soft{{background:{c['chip']};border:none;border-radius:16px;padding:10px 20px;font-size:14px}}
QPushButton#soft:hover{{background:{c['line']}}}
QPushButton#small{{background:{c['field']};border:2px solid {c['line']};border-radius:13px;padding:6px 14px}}
QPushButton#small:hover{{border-color:{c['accent']}}}
QPushButton#dashed{{border:2px dashed {c['line']};border-radius:16px;background:transparent;padding:9px}}
QPushButton#dashed:hover{{background:{c['chip']}}}
QPushButton#link{{border:none;background:transparent;color:{c['muted']};text-decoration:underline;padding:2px}}
QPushButton#close{{background:{c['chip']};border:none;border-radius:18px;font-size:18px;font-weight:800;min-width:36px;min-height:36px}}
QLineEdit,QComboBox,QPlainTextEdit{{background:{c['field']};border:2px solid {c['line']};border-radius:12px;padding:6px 10px;min-height:22px;selection-background-color:{c['accent_soft']}}}
QLineEdit:focus,QComboBox:focus,QPlainTextEdit:focus{{border-color:{c['accent']}}}
QComboBox::drop-down{{border:none;width:24px}}
QMenu{{background:{c['card']};color:{c['text']};border:2px solid {c['line']};border-radius:12px;padding:6px}}
QMenu::item{{padding:6px 22px;border-radius:8px;color:{c['text']}}}
QMenu::item:selected{{background:{c['chip']};color:{c['text']}}}
QComboBox QAbstractItemView{{background:{c['card']};border:2px solid {c['line']};selection-background-color:{c['chip']};selection-color:{c['text']};outline:none}}
QScrollArea,QScrollArea>QWidget>QWidget{{background:transparent;border:none}}
QScrollBar:vertical{{background:{c['chip']};width:16px;margin:2px;border-radius:7px}}
QScrollBar::handle:vertical{{background:{c['muted']};border-radius:6px;min-height:40px;margin:2px}}
QScrollBar::handle:vertical:hover{{background:{c['accent']}}}
QScrollBar::add-page:vertical,QScrollBar::sub-page:vertical{{background:transparent}}
QScrollBar::add-line,QScrollBar::sub-line{{height:0}}
QDialog#plain,QWidget#plain{{background:{c['bg']}}}
QMessageBox{{background:{c['bg']}}}
QMessageBox QLabel{{color:{c['text']}}}
QFrame#msg_user{{background:{c['chip']};border-radius:16px;margin-left:40px}}
QFrame#rail{{background:{c['side']};border-right:2px solid {c['line']}}}
QPushButton#avatar{{background:{c['chip']};border:3px solid transparent;border-radius:26px;font-size:20px;font-weight:800;color:{c['text']}}}
QPushButton#avatar:checked{{border:3px solid {c['accent']};background:{c['card']}}}
QPushButton#avatar:hover{{border-color:{c['line']}}}
QPushButton#avatar[ring="true"],QPushButton#avatar[ring="true"]:checked,QPushButton#avatar[ring="true"]:hover{{border-color:transparent}}
QLabel#tick{{background:{c['accent']};color:{c['on_accent']};border-radius:10px;font-size:11px;font-weight:800}}
QLabel#avatarname{{color:{c['muted']};font-size:11px;padding-bottom:8px}}
QPushButton#railicon{{background:transparent;border:none;border-radius:12px;font-size:18px}}
QPushButton#railicon:hover{{background:{c['chip']}}}
QLabel#pill{{background:{c['chip']};border-radius:13px;padding:4px 12px;font-weight:700}}
QFrame#inputbar{{background:{c['field']};border:2px solid {c['line']};border-radius:24px}}
QFrame#inputbar QPlainTextEdit{{border:none;background:transparent;padding:4px}}
QPushButton#round{{background:{c['chip']};border:none;border-radius:18px;font-size:16px;font-weight:800}}
QPushButton#round:hover{{background:{c['line']}}}
QTextBrowser{{border:none;background:transparent;padding:0}}
QTextBrowser#muted{{color:{c['muted']};font-size:12px}}
QTextBrowser#h2{{font-size:15px;font-weight:800}}
QTextBrowser#codetext{{font-family:Consolas,"Cascadia Mono","Courier New",monospace;font-size:12px}}
QFrame#code{{background:{c['field']};border:2px solid {c['line']};border-radius:10px}}
QFrame#msg_agent{{background:{c['card']};border-radius:16px;margin-right:20px}}
QFrame#msg_agent[reading="true"]{{background:{c['accent_soft']};border:3px solid {c['accent']}}}
QPlainTextEdit{{background:{c['field']};border:2px solid {c['line']};border-radius:14px;padding:6px}}
QToolTip{{background:{c['card']};color:{c['text']};border:2px solid {c['line']};border-radius:8px;padding:4px}}
"""


def bubble_qss(name=None):
    c = colors(name)
    return _scaled(f"#box{{background:{c['card']};border:2px solid {c['line']};border-radius:16px}}"
            f"QTextBrowser{{border:none;background:transparent;font-family:{FONT};font-size:14px;font-weight:{BODY_WEIGHT};color:{c['text']}}}"
            f"QLabel{{color:{c['muted']};font-size:11px}}"
            f"QPushButton{{border:none;color:{c['text']};padding:2px 8px;border-radius:8px;font-weight:700}}"
            f"QPushButton:hover{{background:{c['chip']}}}QPushButton:pressed{{background:{c['line']}}}", _scale)


def round_pixmap(path, size):
    """把一张图裁成圆形头像（居中裁成正方形再画进圆里）。读不出来返回 None。"""
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QPixmap, QPainter, QPainterPath
    src = QPixmap(str(path)) if path else QPixmap()
    if src.isNull():
        return None
    side = min(src.width(), src.height())
    src = src.copy((src.width() - side) // 2, (src.height() - side) // 2, side, side)
    src = src.scaled(size, size, Qt.KeepAspectRatioByExpanding, Qt.SmoothTransformation)
    out = QPixmap(size, size); out.fill(Qt.transparent)
    p = QPainter(out); p.setRenderHint(QPainter.Antialiasing)
    clip = QPainterPath(); clip.addEllipse(0, 0, size, size); p.setClipPath(clip)
    p.drawPixmap(0, 0, src); p.end()
    return out


def make_switch_class():
    """圆形小开关（代替方框复选框）；用到时才建类，免得没有 Qt 时导入失败。"""
    from PySide6.QtCore import Qt, QRectF, QSize
    from PySide6.QtGui import QPainter, QColor
    from PySide6.QtWidgets import QCheckBox

    class Switch(QCheckBox):
        def sizeHint(self):
            fm = self.fontMetrics()
            return QSize(52 + fm.horizontalAdvance(self.text()) + 8, max(28, fm.height() + 6))

        def hitButton(self, pos):
            return self.rect().contains(pos)

        def paintEvent(self, e):
            c = colors()
            p = QPainter(self); p.setRenderHint(QPainter.Antialiasing)
            h = 24; y = (self.height() - h) / 2
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(c["accent"] if self.isChecked() else c["chip"]))
            p.drawRoundedRect(QRectF(2, y, 44, h), h / 2, h / 2)
            p.setBrush(QColor(c["on_accent"] if self.isChecked() else c["card"]))
            kx = 2 + 44 - h + 3 if self.isChecked() else 5
            p.drawEllipse(QRectF(kx, y + 3, h - 6, h - 6))
            p.setPen(QColor(c["text"]))
            f = self.font(); f.setBold(True); p.setFont(f)
            p.drawText(QRectF(54, 0, self.width() - 54, self.height()), Qt.AlignVCenter | Qt.AlignLeft, self.text())
            p.end()
    return Switch


# ---- 窗口记住位置和大小（2026-12-12 用户定：对话窗口、设置窗口打开时用上次的位置宽窄，而且不能跑到屏幕外面）----
def fit_rect(rect, screens, top_margin=0):
    """rect=(x, y, w, h)；screens=[(x, y, w, h), ...] 各屏幕的可用区域（去掉任务栏）。
    返回挪进屏幕里的 (x, y, w, h)：放在跟它重叠最多的那块屏幕（都不重叠就第一块），比屏幕大就缩到屏幕大小。
    top_margin：有系统标题栏的窗口给标题栏留的高度，保证标题栏拖得到。不用 Qt，单独测试。"""
    x, y, w, h = (int(v) for v in rect)
    if not screens:
        return x, y, w, h

    def overlap(s):
        sx, sy, sw, sh = s
        return max(0, min(x + w, sx + sw) - max(x, sx)) * max(0, min(y + h, sy + sh) - max(y, sy))
    sx, sy, sw, sh = max(screens, key=overlap) if any(overlap(s) for s in screens) else screens[0]
    top = sy + top_margin
    w, h = min(w, sw), min(h, sh - top_margin)
    x = max(sx, min(x, sx + sw - w)); y = max(top, min(y, sy + sh - h))
    return x, y, w, h


def window_rect(win):
    g = win.geometry()
    return [g.x(), g.y(), g.width(), g.height()]


def place_window(win, saved, default_size, top_margin=0):
    """saved：上次存的 [x, y, w, h]（没有就 None）。有就照它放（挪进屏幕里），没有就用 default_size 放在主屏幕正中。"""
    from PySide6.QtGui import QGuiApplication
    screens = [(a.x(), a.y(), a.width(), a.height()) for a in (s.availableGeometry() for s in QGuiApplication.screens())]
    if saved and len(saved) == 4:
        rect = saved
    else:
        a = QGuiApplication.primaryScreen().availableGeometry()
        w, h = default_size
        rect = (a.x() + (a.width() - w) // 2, a.y() + (a.height() - h) // 2, w, h)
    x, y, w, h = fit_rect(rect, screens, top_margin)
    win.setGeometry(x, y, w, h)
