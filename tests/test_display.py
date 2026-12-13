import cuddlepuff.display  # noqa: F401


def test_display_imports():
    assert hasattr(cuddlepuff.display, "create")


def test_bubble_fades_out_by_itself():
    """跑完图的气泡：不去关它，过一会儿自己淡出关掉；鼠标在上面、回答还在写的时候不淡。"""
    import time as _t
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QRect
    from cuddlepuff import bus, display
    app = QApplication.instance() or QApplication([]); bus.reset()
    b = display.create(anchor=lambda: QRect(500, 500, 200, 200))
    b.FADE_AFTER = 50
    b.show_text("ComfyUI 跑完了")
    end = _t.time() + 3
    while _t.time() < end and b.isVisible():
        app.processEvents(); _t.sleep(0.02)
    assert not b.isVisible() and b.windowOpacity() == 1.0
    b.begin()                                    # 回答在写：不淡
    end = _t.time() + 0.5
    while _t.time() < end:
        app.processEvents(); _t.sleep(0.02)
    assert b.isVisible()
    b.hide()
