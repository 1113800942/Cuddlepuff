"""chat 模块的技能库窗口（2026-12-15 用户定）：
- 勾选窗：聊天窗口顶上“技能”按钮点开，勾上的技能所有对话共用，勾了马上生效。
- 管理窗：装（文件夹或 .zip/.skill，可一次选多个）、更新（同名已有先问，旧版自动备份）、删除（先问，移进备份夹可恢复）、打开文件夹。
不认识技能库和设置：组装处给一个 lib，里面是这几样函数：
  list() -> [{name, title, description, folder, updated}]；get_on() -> [名字]；set_on([名字])
  inspect(路径) -> {name, title, exists, old_updated, new_updated} 或 None；install(路径) -> 名字；delete(名字) -> bool
确认框都用当前主题的样式，不弹系统的黑框（用户 2026-12-13 定）。"""
import time
from pathlib import Path
from cuddlepuff import theme
from cuddlepuff.i18n import t


def _when(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts)) if ts else "—"


def _confirm(parent, title, text):
    from PySide6.QtWidgets import QMessageBox
    box = QMessageBox(parent); box.setStyleSheet(theme.window_qss()); box.setWindowTitle(title); box.setText(text)
    yes = box.addButton(t("skills.yes"), QMessageBox.AcceptRole); yes.setObjectName("primary")
    no = box.addButton(t("skills.no"), QMessageBox.RejectRole); no.setObjectName("soft")
    box.exec()
    return box.clickedButton() is yes


def _say(parent, text):
    from PySide6.QtWidgets import QMessageBox
    box = QMessageBox(parent); box.setStyleSheet(theme.window_qss()); box.setWindowTitle(t("skills.manage_title")); box.setText(text)
    ok = box.addButton(t("skills.ok"), QMessageBox.AcceptRole); ok.setObjectName("soft")
    box.exec()


def build_pick(parent, lib):   # i18n-fresh：每次打开都新建
    """勾选窗：每个技能一行（勾选框 + 一句话说明），底下“管理技能库”“关闭”。"""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget
    dlg = QDialog(parent); dlg.setWindowTitle(t("skills.pick_title")); dlg.setObjectName("plain")
    dlg.setStyleSheet(theme.window_qss()); dlg.resize(520, 560)
    v = QVBoxLayout(dlg); v.setSpacing(8)
    sub = QLabel(t("skills.pick_sub")); sub.setObjectName("muted"); sub.setWordWrap(True); v.addWidget(sub)
    area = QScrollArea(); area.setWidgetResizable(True); area.setFrameShape(QScrollArea.NoFrame)
    box = QWidget(); bv = QVBoxLayout(box); bv.setContentsMargins(0, 0, 8, 0); bv.setSpacing(6)
    area.setWidget(box); v.addWidget(area, 1)

    def fill():
        while bv.count():
            w = bv.takeAt(0).widget()
            if w is not None:
                w.hide(); w.setParent(None); w.deleteLater()
        on = set(lib["get_on"]())
        items = lib["list"]()
        if not items:
            e = QLabel(t("skills.empty")); e.setObjectName("muted"); e.setWordWrap(True); bv.addWidget(e)
        for s in items:
            row = QWidget(); rv = QVBoxLayout(row); rv.setContentsMargins(0, 2, 0, 2); rv.setSpacing(0)
            c = QCheckBox(s["name"]); c.setChecked(s["name"] in on)
            c.toggled.connect(lambda checked, n=s["name"]: lib["set_on"](
                sorted((set(lib["get_on"]()) | {n}) if checked else (set(lib["get_on"]()) - {n}))))
            rv.addWidget(c)
            d = QLabel(s["description"]); d.setObjectName("muted"); d.setWordWrap(True); d.setContentsMargins(26, 0, 0, 0)
            rv.addWidget(d); bv.addWidget(row)
        bv.addStretch()
    fill()
    row = QHBoxLayout()
    manage = QPushButton(t("skills.manage")); manage.setObjectName("soft")
    manage.clicked.connect(lambda: (build_manage(dlg, lib).exec(), fill()))
    row.addWidget(manage)
    if lib.get("folder"):                       # 打开技能库所在的本地文件夹（2026-12-15 用户）
        from PySide6.QtCore import QUrl
        from PySide6.QtGui import QDesktopServices
        lib_btn = QPushButton(t("skills.open_lib")); lib_btn.setObjectName("soft")
        lib_btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(lib["folder"]())))
        row.addWidget(lib_btn)
    close = QPushButton(t("skills.close")); close.setObjectName("primary"); close.clicked.connect(dlg.accept)
    row.addStretch(); row.addWidget(close); v.addLayout(row)
    return dlg


def build_manage(parent, lib):   # i18n-fresh
    """管理窗：每个技能一行（名字、说明、更新日期、打开文件夹、删除），底下“安装压缩包…”“安装文件夹…”“关闭”。"""
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    from PySide6.QtWidgets import (QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea,
                                   QVBoxLayout, QWidget)
    dlg = QDialog(parent); dlg.setWindowTitle(t("skills.manage_title")); dlg.setObjectName("plain")
    dlg.setStyleSheet(theme.window_qss()); dlg.resize(640, 600)
    v = QVBoxLayout(dlg); v.setSpacing(8)
    area = QScrollArea(); area.setWidgetResizable(True); area.setFrameShape(QScrollArea.NoFrame)
    box = QWidget(); bv = QVBoxLayout(box); bv.setContentsMargins(0, 0, 8, 0); bv.setSpacing(8)
    area.setWidget(box); v.addWidget(area, 1)

    def remove(name):
        if _confirm(dlg, t("skills.delete"), t("skills.delete_confirm", name=name)):
            lib["delete"](name)
            lib["set_on"]([n for n in lib["get_on"]() if n != name])
            fill()

    def fill():
        while bv.count():
            w = bv.takeAt(0).widget()
            if w is not None:
                w.hide(); w.setParent(None); w.deleteLater()
        items = lib["list"]()
        if not items:
            e = QLabel(t("skills.empty")); e.setObjectName("muted"); e.setWordWrap(True); bv.addWidget(e)
        for s in items:
            card = QFrame(); card.setObjectName("note"); cv = QVBoxLayout(card); cv.setContentsMargins(12, 8, 12, 8)
            top = QHBoxLayout()
            n = QLabel(s["name"]); n.setObjectName("h2"); top.addWidget(n, 1)
            when = QLabel(t("skills.updated", when=_when(s["updated"]))); when.setObjectName("muted"); top.addWidget(when)
            cv.addLayout(top)
            d = QLabel(s["description"]); d.setObjectName("muted"); d.setWordWrap(True); cv.addWidget(d)
            btns = QHBoxLayout(); btns.addStretch()
            op = QPushButton(t("skills.open_folder")); op.setObjectName("small")
            op.clicked.connect(lambda _=False, f=s["folder"]: QDesktopServices.openUrl(QUrl.fromLocalFile(f)))
            rm = QPushButton(t("skills.delete")); rm.setObjectName("small")
            rm.clicked.connect(lambda _=False, nm=s["name"]: remove(nm))
            btns.addWidget(op); btns.addWidget(rm); cv.addLayout(btns)
            bv.addWidget(card)
        bv.addStretch()

    def install_paths(paths):
        done, bad = [], []
        for p in paths:
            info = lib["inspect"](p)
            if info is None:
                bad.append(Path(p).name); continue
            if info["exists"] and not _confirm(dlg, t("skills.update"), t("skills.update_confirm", name=info["name"],
                                               old=_when(info["old_updated"]), new=_when(info["new_updated"]))):
                continue
            name = lib["install"](p)
            (done if name else bad).append(name or Path(p).name)
        fill()
        if bad:
            _say(dlg, t("skills.not_skill", names=", ".join(bad)))
        elif done:
            _say(dlg, t("skills.installed", names=", ".join(done)))

    def pick_files():
        fs, _ = QFileDialog.getOpenFileNames(dlg, t("skills.install_zip"), "", "Skill (*.zip *.skill)")
        if fs:
            install_paths(fs)

    def pick_folder():
        d = QFileDialog.getExistingDirectory(dlg, t("skills.install_folder"))
        if d:
            install_paths([d])

    fill()
    row = QHBoxLayout()
    z = QPushButton(t("skills.install_zip")); z.setObjectName("primary"); z.clicked.connect(pick_files)
    f = QPushButton(t("skills.install_folder")); f.setObjectName("soft"); f.clicked.connect(pick_folder)
    close = QPushButton(t("skills.close")); close.setObjectName("soft"); close.clicked.connect(dlg.accept)
    row.addWidget(z); row.addWidget(f)
    if lib.get("folder"):                       # 打开技能库所在的本地文件夹（2026-12-15 用户）
        lb = QPushButton(t("skills.open_lib")); lb.setObjectName("soft")
        lb.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(lib["folder"]())))
        row.addWidget(lb)
    row.addStretch(); row.addWidget(close); v.addLayout(row)
    dlg._install_paths = install_paths          # 测试用：不弹文件对话框直接装
    return dlg
