"""聊天窗口里会换行的文字格和会自己长高的输入框（2026-12-14 用户：长回复要强制换行，不用横着拖；输入框太矮）。
QLabel 只在词的间隔处换行，长路径、长网址会把整个窗口撑宽；WrapText 放不下时在字中间也断开，宽度永远跟着窗口走。"""
from PySide6.QtCore import Qt, QSize
from PySide6.QtGui import QTextCursor, QTextOption
from PySide6.QtWidgets import QFrame, QPlainTextEdit, QSizePolicy, QTextBrowser, QWidget

INPUT_MIN_LINES = 4          # 输入框空着时的高度（行）
INPUT_MAX_SHARE = 0.4        # 最高长到窗口高度的几成，再多就在框里滚动


class WrapText(QTextBrowser):
    """只读文字格，用法同 QLabel（setText）。能选中复制、点链接；高度跟着内容，自己不出滑块。"""
    def __init__(self, text="", name="md", markdown=False):
        super().__init__()
        self._markdown = markdown; self._heights = {}
        self.setObjectName(name); self.setFrameShape(QFrame.NoFrame); self.setOpenExternalLinks(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff); self.setVerticalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        self.setWordWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.document().setDocumentMargin(0)
        sp = QSizePolicy(QSizePolicy.Expanding, QSizePolicy.Minimum); sp.setHeightForWidth(True); self.setSizePolicy(sp)
        self.document().contentsChanged.connect(self._changed)
        self.setText(text)

    def setText(self, text):
        if self._markdown:
            self.setMarkdown(text)
            b = self.document().begin()          # 代码段默认不许换行：改成允许
            while b.isValid():
                f = b.blockFormat()
                if f.nonBreakableLines():
                    f.setNonBreakableLines(False); QTextCursor(b).setBlockFormat(f)
                b = b.next()
        else:
            self.setPlainText(text)

    def _changed(self):
        self._heights.clear(); self.updateGeometry()

    def changeEvent(self, e):                    # 调字号、换主题后高度要重算
        super().changeEvent(e)
        if e.type() in (e.Type.FontChange, e.Type.StyleChange):
            self._changed()

    def hasHeightForWidth(self):
        return True

    def heightForWidth(self, w):
        w = max(1, w)
        if w not in self._heights:
            d = self.document(); old = d.textWidth()
            d.setTextWidth(w); self._heights[w] = int(d.size().height() + 0.999)
            d.setTextWidth(old)
        return self._heights[w]

    def sizeHint(self):
        w = max(1, self.width())
        return QSize(w, self.heightForWidth(w))

    def minimumSizeHint(self):
        return QSize(40, self.fontMetrics().lineSpacing())

    def wheelEvent(self, e):                     # 滚轮交给外面的对话区（上下滚、Ctrl＋滚轮调字号）
        e.ignore()


class ScrollBox(QWidget):
    """对话区滚动框里装消息的那一层。2026-12-15 用户：回复完了下面多出一大截空白。
    原因：Qt 把“最矮能多矮”按每条消息挤到最窄时的高度来算（窄了字就排得很长），滚动框不肯比这个矮，
    于是底下留出空白。这里只报最小宽度、不报最小高度，高度交给按真实宽度算的 heightForWidth。"""
    def minimumSizeHint(self):
        return QSize(super().minimumSizeHint().width(), 0)


class GrowingInput(QPlainTextEdit):
    """输入框：空着时 INPUT_MIN_LINES 行高，字多了自动长高，删掉或发送后缩回。"""
    def __init__(self):
        super().__init__()
        self.document().documentLayout().documentSizeChanged.connect(lambda _size: self.fit())
        self.fit()

    def fit(self):
        line = self.fontMetrics().lineSpacing()
        extra = int(2 * self.document().documentMargin()) + self.height() - self.viewport().height() + 2
        low = INPUT_MIN_LINES * line + extra
        high = max(low, int(self.window().height() * INPUT_MAX_SHARE))
        used, b = 0, self.document().firstBlock()            # 按实际排出来的高度加（自动换行的行、中文字体偏高都算上）
        while b.isValid() and used < high:
            used += self.blockBoundingRect(b).height(); b = b.next()
        h = min(high, max(low, int(used + 0.999) + extra))
        if h != self.height() or h != self.minimumHeight():
            self.setFixedHeight(h)

    def changeEvent(self, e):
        super().changeEvent(e)
        if e.type() in (e.Type.FontChange, e.Type.StyleChange):
            self.fit()

    def resizeEvent(self, e):                    # 边框留白要等排好才准：排完再对一次
        super().resizeEvent(e); self.fit()

    def showEvent(self, e):
        super().showEvent(e); self.fit()
