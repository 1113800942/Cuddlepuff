from cuddlepuff import settings


def test_defaults_and_roundtrip(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    s = settings.load()
    assert s["brain"]["mode"] in ("cli", "openai")
    s["brain"]["model"] = "qwen"
    settings.save(s)
    assert settings.load()["brain"]["model"] == "qwen"


def test_dialog_save_writes_language(tmp_path, monkeypatch):
    """点“保存”真的写回设置（之前变量重名导致保存时崩溃、什么都没存）。"""
    import json
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QComboBox
    from cuddlepuff import settings
    monkeypatch.setenv("APPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    def pick_and_save():
        dlg = QApplication.activeModalWidget()
        ui = dlg.findChild(QComboBox, "ui_language")   # “外观与语言”页的界面语言下拉
        ui.setCurrentIndex(ui.findData("en"))
        dlg.accept()
    QTimer.singleShot(300, pick_and_save)
    settings.edit_dialog(None)
    saved = json.loads(settings.path().read_text(encoding="utf-8"))
    assert saved["ui_language"] == "en"


def test_click_card_switches_detail_and_active(tmp_path, monkeypatch):
    """点另一张档案卡片：下面的详情换成它，保存后它就是正在用的（之前清空详情时崩溃）。"""
    import json
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QPushButton, QLineEdit
    from cuddlepuff import settings
    from cuddlepuff.settings import profiles
    monkeypatch.setenv("APPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    s = settings.load(); s["profiles"].append(profiles.new_profile("codex")); settings.save(s)
    seen = {}
    def act():
        dlg = QApplication.activeModalWidget()
        from PySide6.QtWidgets import QLabel
        cards = [b for b in dlg.findChildren(QPushButton) if b.objectName() == "pcard" and b.isVisible()
                 and any(l.text() == "Codex" for l in b.findChildren(QLabel))]
        cards[0].click(); app.processEvents()
        seen["name"] = [e.text() for e in dlg.findChildren(QLineEdit) if e.isVisible()]
        dlg.accept()
    QTimer.singleShot(300, act)
    settings.edit_dialog(None)
    saved = json.loads(settings.path().read_text(encoding="utf-8"))
    codex = next(p for p in saved["profiles"] if p["provider"] == "codex")
    assert saved["active_profile"] == codex["id"]
    assert "Codex" in seen["name"]


def test_featured_ghost_card_creates_profile(tmp_path, monkeypatch):
    """主流几家没建档案时显示“未设置”虚线卡片；点一下就建好这家的档案并选中。"""
    import json
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QPushButton, QLabel
    from cuddlepuff import settings
    monkeypatch.setenv("APPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    settings.save(settings.load())
    seen = {}
    def act():
        dlg = QApplication.activeModalWidget()
        ghosts = [b for b in dlg.findChildren(QPushButton) if b.objectName() == "pghost" and b.isVisible()]
        seen["n"] = len(ghosts)
        g = next(b for b in ghosts if any(l.text() == "Gemini" for l in b.findChildren(QLabel)))
        g.click(); app.processEvents()
        seen["after"] = len([b for b in dlg.findChildren(QPushButton) if b.objectName() == "pghost" and b.isVisible()])
        dlg.accept()
    QTimer.singleShot(300, act)
    settings.edit_dialog(None)
    saved = json.loads(settings.path().read_text(encoding="utf-8"))
    gem = next(p for p in saved["profiles"] if p["provider"] == "gemini")
    assert saved["active_profile"] == gem["id"] and seen["after"] == seen["n"] - 1



def test_corner_delete_and_hide(tmp_path, monkeypatch):
    """卡片角上的 ×：真卡片删掉（保存后生效，主流的不再冒出“未设置”）；“未设置”卡片点 × 收起。"""
    import json
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QPushButton, QLabel
    from cuddlepuff import settings
    from cuddlepuff.settings import profiles
    monkeypatch.setenv("APPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    s = settings.load(); s["profiles"].append(profiles.new_profile("codex")); settings.save(s)
    def card(dlg, kind, name):
        return next(b for b in dlg.findChildren(QPushButton) if b.objectName() == kind and b.isVisible()
                    and any(l.text() == name for l in b.findChildren(QLabel)))
    def act():
        dlg = QApplication.activeModalWidget()
        next(x for x in card(dlg, "pcard", "Codex").findChildren(QPushButton) if x.objectName() == "cardx").click(); app.processEvents()
        next(x for x in card(dlg, "pghost", "Grok").findChildren(QPushButton) if x.objectName() == "cardx").click(); app.processEvents()
        dlg.accept()
    QTimer.singleShot(300, act)
    settings.edit_dialog(None)
    saved = json.loads(settings.path().read_text(encoding="utf-8"))
    assert all(p["provider"] != "codex" for p in saved["profiles"])
    assert "codex" in saved["hidden_featured"] and "grok" in saved["hidden_featured"]



def test_wheel_does_not_change_combo_and_no_duplicate(tmp_path, monkeypatch):
    """滚轮划过下拉框不改选项；“哪一家”不能改；＋ 选已有的家只选中，不建第二张。"""
    import json
    from PySide6.QtCore import QTimer, QPoint, QPointF, Qt
    from PySide6.QtGui import QWheelEvent
    from PySide6.QtWidgets import QApplication, QComboBox, QLineEdit
    from cuddlepuff import settings
    from cuddlepuff.settings import profiles
    monkeypatch.setenv("APPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    s = settings.load(); s["profiles"].append(profiles.new_profile("codex")); settings.save(s)
    seen = {}
    def act():
        dlg = QApplication.activeModalWidget()
        combos = [c for c in dlg.findChildren(QComboBox) if c.count() > 1]
        before = [c.currentIndex() for c in combos]
        for c in combos:
            ev = QWheelEvent(QPointF(5, 5), QPointF(5, 5), QPoint(0, 0), QPoint(0, -120), Qt.NoButton, Qt.NoModifier, Qt.NoScrollPhase, False)
            app.sendEvent(c, ev)
        seen["same"] = before == [c.currentIndex() for c in combos]
        seen["ro"] = all(e.isReadOnly() for e in dlg.findChildren(QLineEdit) if e.text() in ("Grok", "Codex") and e.isVisible() and e.isReadOnly())
        dlg.accept()
    QTimer.singleShot(300, act)
    settings.edit_dialog(None)
    assert seen["same"]
    saved = json.loads(settings.path().read_text(encoding="utf-8"))
    assert sum(p["provider"] == "codex" for p in saved["profiles"]) == 1


def test_voice_per_agent(tmp_path, monkeypatch):
    """每一家记自己的声音；空 id＝当前默认那家；换了发 agents.changed（左栏重画）。"""
    from cuddlepuff import bus
    monkeypatch.setenv("APPDATA", str(tmp_path)); bus.reset()
    s = settings.load(); pid = s["profiles"][0]["id"]; s["active_profile"] = pid; settings.save(s)
    seen = []
    bus.subscribe("agents.changed", lambda: seen.append(1))
    assert settings.voice_of(pid) == ""
    settings.set_voice(pid, "k:70")
    assert settings.voice_of(pid) == "k:70" and settings.voice_of("") == "k:70" and seen == [1]


def test_ai_workdir_outside_project(tmp_path, monkeypatch):
    """AI 们在“文档\\Cuddlepuff”里干活，不在桌宠的程序文件夹里（不然会读到项目自己的文件）。"""
    from pathlib import Path
    monkeypatch.setenv("APPDATA", str(tmp_path))
    d = settings.workdir()
    root = Path(settings.__file__).resolve().parents[2]
    assert d.is_dir() and d.name == "Cuddlepuff" and root not in d.parents and d != root
    assert settings.brain_for("")["workdir"] == str(d)


def test_set_model_api_and_acp(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    s = settings.load(); p = s["profiles"][0]; pid = p["id"]
    p["mode"] = "api"; settings.save(s)
    settings.set_model(pid, "model", "grok-5")
    assert next(x for x in settings.load()["profiles"] if x["id"] == pid)["model"] == "grok-5"
    settings.set_model(pid, "effort", "high")
    assert settings.brain_for(pid)["acp_options"] == {"effort": "high"}


def test_window_grows_with_text_and_can_resize(tmp_path, monkeypatch):
    """字放大后设置窗口也跟着变大（不超出屏幕），而且能拖着改大小（2026-12-11 用户：字大了窗口没变，内容被挡住又拉不动）。"""
    from PySide6.QtCore import QTimer
    from PySide6.QtWidgets import QApplication, QSizeGrip
    from cuddlepuff import settings, theme
    monkeypatch.setenv("APPDATA", str(tmp_path))
    app = QApplication.instance() or QApplication([])
    seen = {}
    def act():
        dlg = QApplication.activeModalWidget()
        scr = dlg.screen().availableGeometry()
        seen["size"] = (dlg.width(), dlg.height()); seen["scr"] = (scr.width(), scr.height())
        seen["fixed"] = dlg.minimumSize() == dlg.maximumSize()
        seen["grip"] = bool(dlg.findChildren(QSizeGrip))
        dlg.reject()
    old = theme.scale()
    theme.set_scale(1.6)
    try:
        QTimer.singleShot(300, act)
        settings.edit_dialog(None)
    finally:
        theme.set_scale(old)
    w, h = seen["size"]; sw, sh = seen["scr"]
    assert w >= min(int(900 * 1.6), int(sw * 0.95)) - 2 and h >= min(int(650 * 1.6), int(sh * 0.92)) - 2
    assert w <= sw and h <= sh
    assert not seen["fixed"] and seen["grip"]
