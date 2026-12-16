"""对话区回复完不在底下留空白（2026-12-15 用户报）：装消息的那一层不报最小高度，高度只按真实宽度算。"""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QScrollArea, QVBoxLayout
from cuddlepuff.chat.textview import ScrollBox, WrapText

app = QApplication.instance() or QApplication([])


def test_no_blank_under_long_text():
    area = QScrollArea(); area.setWidgetResizable(True); area.resize(1200, 500)
    box = ScrollBox(); lay = QVBoxLayout(box); lay.addStretch()
    t = WrapText("很长的一段话。" * 900, markdown=True); lay.insertWidget(0, t)
    area.setWidget(box); area.show()
    for _ in range(30):
        app.processEvents()
    assert box.minimumSizeHint().height() == 0
    blank = box.height() - t.geometry().bottom()
    assert box.height() > area.viewport().height()          # 真的需要滚动
    assert blank < 40, blank                                # 底下只剩边距，不是一大截空白
    area.close()
