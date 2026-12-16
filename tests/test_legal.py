"""使用协议（2026-12-15 用户定）：第一次打开先同意；“同意并继续”要先勾“我已阅读并同意”；只看时只有“关闭”。"""
import os
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication, QCheckBox, QPushButton, QLabel
from cuddlepuff import legal, i18n, contracts
from cuddlepuff.i18n import t

app = QApplication.instance() or QApplication([])


def _buttons(d):
    return {b.text(): b for b in d.findChildren(QPushButton)}


def test_accept_needs_tick():
    i18n.set_language("zh")
    d = legal.build_dialog(require=True)
    bs = _buttons(d)
    ok = bs[t("legal.accept")]
    assert not ok.isEnabled() and t("legal.decline") in bs
    d.findChildren(QCheckBox)[0].setChecked(True)
    assert ok.isEnabled()


def test_view_only_has_close_and_vendor_links():
    i18n.set_language("en")
    d = legal.build_dialog(require=False)
    assert list(_buttons(d)) == [t("legal.close")] and not d.findChildren(QCheckBox)
    html = " ".join(l.text() for l in d.findChildren(QLabel))
    assert all(u in html for _, u in legal.VENDOR_LINKS)
    assert "AI can make mistakes" in t("legal.body") and "AI can make mistakes" in t("settings.shell_note")


def test_every_language_has_the_agreement_and_event_exists():
    for code in i18n.available():
        i18n.set_language(code)
        for k in ("legal.title", "legal.body", "legal.accept", "legal.decline", "legal.agree_check", "legal.link"):
            assert t(k) != k
    contracts.check("ui.open_legal", {})
