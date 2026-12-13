"""speech 模块的克隆声音小窗口：选一段录音 → 自动听出里面每一句（带起止时间）→ 只留开头完整的几句（≤12 秒），录音和文字一起截齐 → 起名 → 试听 → 保存。
保存后发 voices.changed（声音菜单重画）；从哪一家的菜单打开的，就顺手把那一家换成这个声音（交给组装处给的 on_saved）。
不认识设置、对话窗口；听字用的 transcribe(audio16k) -> (语言, [(开始秒, 结束秒, 文字)]) 由组装处给（语音识别模块的 transcribe_segments）。"""
import shutil, threading, time
from pathlib import Path
from cuddlepuff import bus, theme
from cuddlepuff.i18n import t
from cuddlepuff.speech import CLONE_SECONDS, CLONE_MIN, DRAFT, load_audio, pick_reference, save_clone

REF_RATE = 48000   # 参考录音存 48k：MOSS 是 48k 模型，以前按 ZipVoice 存的 24k 念出来发闷、英文含糊（2026-12-12 用户试听确认）
# 不想在本地导入的人，去用户自己在 RunningHub 发布的声音克隆应用做，带邀请码（2026-12-12 用户定；链接只在这一处）
ONLINE_CLONE_URL = "https://www.runninghub.ai/zh-cn/ai-detail/2131983319041675266?inviteCode=aolwbd1n"


def open_dialog(parent, voices_dir, transcribe, on_saved=None, engine_ready=True):   # i18n-fresh：每次打开都新建
    from PySide6.QtCore import QObject, Qt, Signal
    from PySide6.QtWidgets import (QDialog, QFileDialog, QHBoxLayout, QLabel, QLineEdit, QPlainTextEdit,
                                   QPushButton, QVBoxLayout)
    voices_dir = Path(voices_dir)
    draft = voices_dir / DRAFT
    state = {"samples": None, "file": "", "lang": "", "extra": None}

    class Sig(QObject):
        heard = Signal(str, object)      # (语言, 句子列表)
        heard2 = Signal(str, object)     # 另一种语言那段录音的
        failed = Signal(str)
    sig = Sig()

    dlg = QDialog(parent); dlg.setWindowTitle(t("clone.title")); dlg.setObjectName("plain")
    dlg.setStyleSheet(theme.window_qss()); dlg.resize(480, 430)
    v = QVBoxLayout(dlg); v.setSpacing(8)
    note = QLabel(t("clone.notice")); note.setWordWrap(True); note.setObjectName("muted"); v.addWidget(note)
    # 链接用主题的强调色、加粗加下划线（12-12 用户：默认链接色在暖色主题的浅黄底上几乎看不见）
    acc = theme.colors()["accent"]
    online = QLabel(f'<a href="{ONLINE_CLONE_URL}" style="color:{acc};font-weight:700;text-decoration:underline">{t("clone.online")}</a>')
    online.setOpenExternalLinks(True); online.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
    online.setWordWrap(True); v.addWidget(online)
    if not engine_ready:
        miss = QLabel(t("clone.need_model")); miss.setWordWrap(True); v.addWidget(miss)
    row = QHBoxLayout()
    pick = QPushButton(t("clone.pick")); pick.setObjectName("small"); row.addWidget(pick)
    fname = QLabel(t("clone.no_file")); fname.setObjectName("muted"); fname.setWordWrap(True); row.addWidget(fname, 1)
    v.addLayout(row)
    v.addWidget(QLabel(t("clone.text")))
    text = QPlainTextEdit(); text.setPlaceholderText(t("clone.text_hint")); text.setFixedHeight(90); v.addWidget(text)
    # 同一个人另一种语言的录音（可以不加）：中文录音克隆的声音念英文会跑偏像换了个人，配一段英文录音就好（反过来也一样）
    row2 = QHBoxLayout()
    pick2 = QPushButton(t("clone.pick_other")); pick2.setObjectName("small"); row2.addWidget(pick2)
    fname2 = QLabel(t("clone.other_hint")); fname2.setObjectName("muted"); fname2.setWordWrap(True); row2.addWidget(fname2, 1)
    v.addLayout(row2)
    v.addWidget(QLabel(t("clone.name")))
    name = QLineEdit(); v.addWidget(name)
    status = QLabel(""); status.setObjectName("muted"); status.setWordWrap(True); v.addWidget(status)
    v.addStretch()
    btns = QHBoxLayout(); btns.addStretch()
    prev = QPushButton(t("clone.preview")); prev.setObjectName("soft")
    save = QPushButton(t("clone.save")); save.setObjectName("primary")
    cancel = QPushButton(t("clone.cancel")); cancel.setObjectName("soft")
    for b in (cancel, prev, save):
        btns.addWidget(b)
    v.addLayout(btns)

    def ready():
        ok = state["samples"] is not None and bool(text.toPlainText().strip())
        prev.setEnabled(ok and engine_ready); save.setEnabled(ok and bool(name.text().strip()))

    def choose():
        f, _ = QFileDialog.getOpenFileName(dlg, t("clone.pick"), "", "Audio (*.wav *.mp3 *.m4a *.flac *.ogg *.aac *.wma)")
        if not f:
            return
        try:
            x = load_audio(f, REF_RATE)[: REF_RATE * CLONE_SECONDS]
        except Exception as e:
            status.setText(t("clone.failed", err=str(e)[:200])); return
        if len(x) < REF_RATE * CLONE_MIN:
            status.setText(t("clone.too_short")); return
        state["samples"], state["file"], state["raw"] = None, f, x      # 先不算选好：要等听完、截齐
        fname.setText(f"{Path(f).name}")
        if not name.text().strip():
            name.setText(Path(f).stem[:30])
        status.setText(t("clone.listening")); text.clear(); ready()

        def work():                                   # 听录音里每一句话：在后台做，不卡窗口
            try:
                import numpy as np
                a16 = np.interp(np.linspace(0, len(x) - 1, int(len(x) * 16000 / REF_RATE)), np.arange(len(x)), x)
                lang, segs = transcribe(a16.astype("float32"))
                sig.heard.emit(lang or "", segs)
            except Exception as e:
                sig.failed.emit(str(e)[:200])
        threading.Thread(target=work, daemon=True).start()

    def heard(lang, segs):
        if lang and lang not in ("zh", "en"):
            status.setText(t("clone.lang_other")); return
        pick = pick_reference(segs)
        if pick is None:
            status.setText(t("clone.heard_nothing") if not segs else t("clone.too_short")); return
        a, b, words = pick
        state["lang"] = lang or ""
        raw = state["raw"]
        state["samples"] = raw[int(a * REF_RATE): int(b * REF_RATE)]          # 录音只留这几句，和文字对齐
        fname.setText(f"{Path(state['file']).name} · {b - a:.1f}s")
        text.setPlainText(words)
        note_ = t("clone.trimmed", sec=f"{b - a:.1f}")
        if lang == "en":
            note_ += "\n" + t("clone.en_hint")
        status.setText(note_); ready()

    def choose_other():
        f, _ = QFileDialog.getOpenFileName(dlg, t("clone.pick_other"), "", "Audio (*.wav *.mp3 *.m4a *.flac *.ogg *.aac *.wma)")
        if not f:
            return
        try:
            x = load_audio(f, REF_RATE)[: REF_RATE * CLONE_SECONDS]
        except Exception as e:
            status.setText(t("clone.failed", err=str(e)[:200])); return
        state["raw2"], state["file2"], state["extra"] = x, f, None
        fname2.setText(Path(f).name); status.setText(t("clone.listening"))

        def work():
            try:
                import numpy as np
                a16 = np.interp(np.linspace(0, len(x) - 1, int(len(x) * 16000 / REF_RATE)), np.arange(len(x)), x)
                lang, segs = transcribe(a16.astype("float32"))
                sig.heard2.emit(lang or "", segs)
            except Exception as e:
                sig.failed.emit(str(e)[:200])
        threading.Thread(target=work, daemon=True).start()

    def heard2(lang, segs):
        if lang not in ("zh", "en") or (state["lang"] and lang == state["lang"]):
            status.setText(t("clone.other_same")); return
        pick = pick_reference(segs)
        if pick is None:
            status.setText(t("clone.too_short")); return
        a, b, words = pick
        state["extra"] = (lang, state["raw2"][int(a * REF_RATE): int(b * REF_RATE)], REF_RATE, words)
        fname2.setText(f"{Path(state['file2']).name} · {b - a:.1f}s · {words}")
        status.setText(t("clone.other_ok"))

    def do_preview():
        save_clone(draft, name.text().strip() or "draft", state["samples"], REF_RATE, text.toPlainText().strip(), state["extra"])
        status.setText(t("clone.previewing"))          # 克隆的声音要先合成几秒，告诉用户在做
        bus.publish("speech.preview", voice="clone:" + str(draft))

    def do_save():
        folder = voices_dir / f"v{int(time.time())}"
        save_clone(folder, name.text().strip(), state["samples"], REF_RATE, text.toPlainText().strip(), state["extra"])
        shutil.rmtree(draft, ignore_errors=True)
        bus.publish("voices.changed")
        if on_saved:
            on_saved("clone:" + str(folder))
        dlg.accept()

    def close_up():
        shutil.rmtree(draft, ignore_errors=True)      # 试听用的临时声音不留

    sig.heard.connect(heard); sig.heard2.connect(heard2); pick2.clicked.connect(choose_other); sig.failed.connect(lambda e: status.setText(t("clone.failed", err=e)))
    pick.clicked.connect(choose); prev.clicked.connect(do_preview); save.clicked.connect(do_save)
    cancel.clicked.connect(dlg.reject); dlg.finished.connect(lambda *_: close_up())
    text.textChanged.connect(ready); name.textChanged.connect(ready)
    ready()
    dlg.setWindowModality(Qt.NonModal); dlg.show()
    return dlg
