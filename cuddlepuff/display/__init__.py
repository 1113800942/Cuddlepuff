"""display 模块：把大脑的回答显示成桌宠旁边的气泡（长了自动带滚动条），可复制，点 × 关掉。
收 brain.reply，发 avatar.say（让形象张嘴）和 avatar.set_state。
ACP 模式下还收 brain.delta（回答一段段显示）、brain.activity（在用的工具）、brain.permission（要你同意的操作，
点按钮回 ui.permission_answer）；回答过程中有“停止”按钮（发 brain.stop）。"""
from cuddlepuff import bus
from cuddlepuff.i18n import t
from cuddlepuff import theme


def create(anchor, get_settings=None):
    """anchor() 返回桌宠窗口的位置矩形，用来把气泡放在它上方。"""
    from PySide6.QtCore import Qt, QTimer
    from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QTextBrowser, QPushButton, QApplication,
                                   QSizeGrip, QLabel)

    class Bubble(QWidget):
        def __init__(self):
            super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
            self.setAttribute(Qt.WA_TranslucentBackground)
            box = QWidget(self); box.setObjectName("box")
            box.setStyleSheet(theme.bubble_qss()); self._box = box   # 颜色跟预制风格走
            lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.addWidget(box)
            v = QVBoxLayout(box); v.setContentsMargins(12, 6, 12, 10)
            top = QHBoxLayout()
            self.handle = QLabel(t("bubble.drag")); self.handle.setStyleSheet("color:#b09a9a;font-size:11px")
            top.addWidget(self.handle); top.addStretch()
            cp = QPushButton(t("bubble.copy")); x = QPushButton("×"); top.addWidget(cp); top.addWidget(x); v.addLayout(top)
            self.login = QPushButton(t("bubble.login")); self.login.hide()
            self.login.setStyleSheet("background:#ff7a59;color:white;font-weight:bold;padding:4px 12px")
            self.login_cmd = ""
            self.login.clicked.connect(lambda: open_login(self.login_cmd))
            self.explain = QPushButton(t("bubble.explain")); self.explain.hide(); self.explain_q = ""   # 出错时“让 AI 分析”
            self.explain.setStyleSheet("background:#7a6cff;color:white;font-weight:bold;padding:4px 12px")
            self.explain.clicked.connect(lambda: (self.explain.hide(), bus.publish("ui.open_chat", image="", text=self.explain_q)))
            self.txt = QTextBrowser(); self.txt.setOpenExternalLinks(True); v.addWidget(self.txt)
            self.activity = QLabel(""); self.activity.setWordWrap(True); self.activity.hide()   # 它正在用什么工具
            self.activity.setStyleSheet("color:#8a7a7a;font-size:12px"); v.addWidget(self.activity)
            self.perm = QWidget(); self.perm.hide(); pv = QVBoxLayout(self.perm); pv.setContentsMargins(0, 4, 0, 4)
            self.perm_q = QLabel(""); self.perm_q.setWordWrap(True); self.perm_q.setStyleSheet("font-weight:bold")
            pv.addWidget(self.perm_q); self.perm_row = QHBoxLayout(); pv.addLayout(self.perm_row); v.addWidget(self.perm)
            self.stop = QPushButton(t("bubble.stop")); self.stop.hide()
            self.stop.setStyleSheet("background:#e5484d;color:white;font-weight:bold;padding:4px 12px")
            self.stop.clicked.connect(lambda: (self.stop.setEnabled(False), bus.publish("brain.stop")))
            grip = QHBoxLayout(); grip.addWidget(self.login); grip.addWidget(self.explain); grip.addWidget(self.stop); grip.addStretch(); grip.addWidget(QSizeGrip(box)); v.addLayout(grip)   # 右下角拖动改大小
            self.streaming = False
            self._drag = None; self._sized = False
            self.setMinimumSize(240, 120)
            def _copy():
                QApplication.clipboard().setText(self.txt.toPlainText())
                cp.setText(t("bubble.copied")); cp.setStyleSheet("color:#2f8f4e;font-weight:bold")   # 点了有反馈
                QTimer.singleShot(1500, lambda: (cp.setText(t("bubble.copy")), cp.setStyleSheet("")))
            cp.clicked.connect(_copy)
            x.clicked.connect(self.hide)
            def _retranslate(code):           # 换界面语言时当场换字
                self.handle.setText(t("bubble.drag")); cp.setText(t("bubble.copy")); self.login.setText(t("bubble.login")); self.explain.setText(t("bubble.explain"))
                self.stop.setText(t("bubble.stop"))
            bus.subscribe("ui.language_changed", _retranslate)
            bus.subscribe("ui.theme_changed", lambda name: self._box.setStyleSheet(theme.bubble_qss(name)))

        # 按住顶部那一行拖动气泡
        def mousePressEvent(self, e):
            if e.position().y() < 34:
                self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()

        def mouseMoveEvent(self, e):
            if self._drag is not None:
                self.move(e.globalPosition().toPoint() - self._drag)

        def mouseReleaseEvent(self, e):
            self._drag = None

        # ---- 过一会儿自己淡出（用户 2026-12-11：跑完图的气泡不关就一直在）----
        FADE_AFTER = 30_000                # 30 秒没人碰它就慢慢淡掉；鼠标放在上面不淡、要你点选的时候不淡

        def _fade_timer(self):
            if not hasattr(self, "_ft"):
                from PySide6.QtCore import QPropertyAnimation
                self._ft = QTimer(self); self._ft.setSingleShot(True); self._ft.timeout.connect(self._fade_out)
                self._anim = QPropertyAnimation(self, b"windowOpacity", self); self._anim.setDuration(1500)
                self._anim.setStartValue(1.0); self._anim.setEndValue(0.0)
                self._anim.finished.connect(lambda: (self.hide(), self.setWindowOpacity(1.0)))
            return self._ft

        def fade_later(self):
            self._fade_timer().start(self.FADE_AFTER)

        def keep(self):                   # 有新内容 / 鼠标在上面：不淡出，恢复不透明
            self._fade_timer().stop(); self._anim.stop(); self.setWindowOpacity(1.0)

        def _fade_out(self):
            if self.underMouse() or self.perm.isVisible() or self.stop.isVisible():
                self.fade_later(); return          # 还在用：过会儿再看
            self._anim.start()

        def enterEvent(self, e):
            super().enterEvent(e); self.keep()

        def leaveEvent(self, e):
            super().leaveEvent(e)
            if self.isVisible() and not self.stop.isVisible():
                self.fade_later()

        def show_text(self, text, login_cmd="", fade=True):
            self.keep()
            self.txt.setPlainText(text)
            self.login_cmd = login_cmd; self.login.setVisible(bool(login_cmd)); self.explain.hide()
            if not self._sized:            # 用户自己拉过大小就保持用户的大小和位置
                scr = QApplication.primaryScreen().availableGeometry()
                w = 460
                self.txt.document().setTextWidth(w - 40)
                doc_h = int(self.txt.document().size().height()) + 80
                h = max(120, min(doc_h, int(scr.height() * 0.6)))
                self.resize(w, h)
                g = anchor()
                self.move(max(scr.left(), min(g.center().x() - w // 2, scr.right() - w)), max(scr.top(), g.top() - h + 30))
            self.show(); self.raise_()
            if fade:
                self.fade_later()

        # ---- 回答进行中（ACP 模式会一段段来）----
        def begin(self):
            self.streaming = False
            self.activity.hide(); self.perm.hide()
            self.stop.setEnabled(True); self.stop.show()
            self.show_text(t("bubble.thinking"), fade=False)

        def add_delta(self, text):
            if not self.streaming:
                self.streaming = True; self.txt.clear()
            from PySide6.QtGui import QTextCursor
            c = self.txt.textCursor(); c.movePosition(QTextCursor.End); c.insertText(text)
            self.txt.setTextCursor(c); self.txt.ensureCursorVisible()
            self.keep()
            if not self.isVisible():
                self.show()

        def set_activity(self, kind, title, status):
            if kind == "thought":
                self.activity.setText(t("bubble.thinking"))
            else:
                key = {"completed": "bubble.tool_done", "failed": "bubble.tool_failed"}.get(status, "bubble.tool_running")
                self.activity.setText(t(key, title=title or "…"))
            self.activity.show()

        def ask_permission(self, request_id, title, options):
            while self.perm_row.count():
                w = self.perm_row.takeAt(0).widget()
                if w is not None:
                    w.hide(); w.setParent(None); w.deleteLater()
            self.perm_q.setText(t("bubble.permission", title=title or "…"))
            def answer(oid):
                self.perm.hide(); bus.publish("ui.permission_answer", request_id=request_id, option_id=oid)
            for o in options:
                b = QPushButton(o.get("name") or o.get("id", "")); b.setObjectName(o.get("kind", ""))
                allow = o.get("kind", "").startswith("allow")      # 允许：醒目的绿色；拒绝：淡灰色
                b.setStyleSheet("background:#3b9b5b;color:white;font-weight:bold;padding:4px 12px;border-radius:8px" if allow
                                else "background:#ece6e6;color:#5a4a4a;padding:4px 12px;border-radius:8px")
                b.clicked.connect(lambda _=False, oid=o.get("id", ""): answer(oid)); self.perm_row.addWidget(b)
            self.perm_row.addStretch()
            self.keep(); self.perm.show(); self.show(); self.raise_()

        def finish(self):
            self.streaming = False
            self.stop.hide(); self.activity.hide(); self.perm.hide()
            self.fade_later()

        def resizeEvent(self, e):
            if self.isVisible() and e.spontaneous():
                self._sized = True
            super().resizeEvent(e)

    bubble = Bubble()

    chat_open = {"v": False}            # 对话窗口开着时，回答都在窗口里，桌宠旁边不弹气泡
    def on_chat_visible(visible):
        chat_open["v"] = visible
        if visible:
            bubble.finish(); bubble.hide()
    bus.subscribe("ui.chat_visible", on_chat_visible)

    def on_reply(text, ok, login_cmd, **_):
        bubble.finish()
        if not text:                    # 群聊里没话可说的那家
            return
        if chat_open["v"] and not login_cmd:
            bus.publish("avatar.set_state", state="idle" if ok else "error")
            if ok:
                bus.publish("avatar.say", text=text)
            return
        bubble.show_text(text, login_cmd)
        bus.publish("avatar.set_state", state="idle" if ok else "error")
        if ok:
            bus.publish("avatar.say", text=text)

    bus.subscribe("brain.reply", on_reply)
    bus.subscribe("brain.ask", lambda text, image, **_: None if chat_open["v"] else bubble.begin())
    bus.subscribe("brain.delta", lambda text, **_: None if chat_open["v"] else bubble.add_delta(text))
    bus.subscribe("brain.activity", lambda kind, title, status, **_: None if chat_open["v"] else bubble.set_activity(kind, title, status))
    bus.subscribe("brain.permission", lambda request_id, title, options, **_: None if chat_open["v"] else bubble.ask_permission(request_id, title, options))

    from PySide6.QtCore import QObject
    speaker = {"tts": None}

    def say(text):
        """系统自带的语音合成念一句（声音以后可换成自定义）。
        按文字的语言挑声音；系统里没装这种语言的声音（比如没有中文语音包）就只响一声提示音。"""
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
            if speaker["tts"] is None:
                speaker["tts"] = QTextToSpeech()
            tts = speaker["tts"]
            cjk = any(0x4E00 <= ord(ch) <= 0x9FFF for ch in text)
            want = "zh" if cjk else "en"
            loc = next((l for l in tts.availableLocales() if l.name().startswith(want)), None)
            if loc is None:
                _beep()
                if not speaker.get("warned"):
                    speaker["warned"] = True
                    bubble.show_text(bubble.txt.toPlainText() + "\n\n" + t("bubble.no_voice"))
                return
            tts.setLocale(loc)
            tts.say(text)
        except Exception:
            _beep()

    def on_done(source, summary):
        c = get_settings()["comfy"] if get_settings else {}
        bus.publish("avatar.set_state", state="done")
        bubble.show_text(summary)
        done_text = c.get("done_text") or t("comfy.done_text")
        if c.get("speak_done", True):
            say(done_text)
            bus.publish("avatar.say", text=done_text)

    def on_error(source, message, log_tail):
        c = get_settings()["comfy"] if get_settings else {}
        bus.publish("avatar.set_state", state="error")
        bubble.show_text(message)
        if c.get("explain_errors", True):           # 找谁分析由对话窗口按侧边栏勾选定；没勾就回 ui.explain_offer → 出按钮
            bus.publish("ui.explain_error", text=t("comfy.explain_prompt", message=message, log=log_tail[-1200:]))

    bus.subscribe("task.done", on_done)
    bus.subscribe("task.error", on_error)
    def on_explain_offer(text):                 # 侧边栏没勾 AI：报错气泡上出“让 AI 分析”按钮
        bubble.explain_q = text; bubble.explain.show(); bubble.keep()
    bus.subscribe("ui.explain_offer", on_explain_offer)
    bus.subscribe("speech.problem", lambda text: bubble.show_text(text))   # 朗读出问题（如克隆声音用不了）：气泡里说一声

    def on_already_running():     # 又双击了一次图标：告诉用户“我已经开着啦”
        bubble.show_text(t("bubble.here"))
        bus.publish("avatar.say", text=t("bubble.here"))

    bus.subscribe("app.already_running", on_already_running)
    def play_clip(path):
        """视频彩蛋：抠掉背景的透明动图（WebP），在桌宠旁边的透明无框窗口里放一遍——只看得到人物，没有框；
        放完自己关，点一下也关。彩蛋一律不出声（用户 2026-12-12），动图本来就没有声音。"""
        from PySide6.QtCore import QSize
        from PySide6.QtGui import QMovie
        old, play_clip.win = getattr(play_clip, "win", None), None
        if old is not None:
            try:
                old.close()
            except RuntimeError:            # 上一段放完已经自己关掉删除了（2026-12-12 修：以前这里报错，第二次就不出了）
                pass
        w = QWidget(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
        w.destroyed.connect(lambda *_: setattr(play_clip, "win", None) if getattr(play_clip, "win", None) is w else None)
        w.setObjectName("egg"); w.setAttribute(Qt.WA_TranslucentBackground); w.setAttribute(Qt.WA_DeleteOnClose)
        lay = QVBoxLayout(w); lay.setContentsMargins(0, 0, 0, 0)
        lb = QLabel(w); lb.setAlignment(Qt.AlignCenter); lay.addWidget(lb)
        movie = QMovie(path, parent=w)
        if not movie.isValid():
            w.deleteLater(); return None
        movie.jumpToFrame(0)
        src = movie.currentImage().size()
        a = anchor(); h = max(260, min(420, a.height() + 60)); wd = max(1, round(h * src.width() / max(1, src.height())))
        movie.setScaledSize(QSize(wd, h)); lb.setMovie(movie)
        w.resize(wd, h); w.move(max(0, a.left() - wd - 10), max(0, a.bottom() - h))
        last = movie.frameCount() - 1
        movie.frameChanged.connect(lambda n: QTimer.singleShot(1000 // 24, w.close) if last > 0 and n >= last else None)   # 只放一遍
        QTimer.singleShot(max(2000, (last + 1) * 1000 // 24 + 1500), w.close)   # 保险：只有一帧、或动图没发信号时，到点也关
        lb.mousePressEvent = lambda e: w.close()
        w.show(); movie.start(); play_clip.win = w
        return w

    bus.subscribe("avatar.play_clip", play_clip)
    bubble.play_clip = play_clip
    return bubble


def _beep():
    try:
        import sys
        if sys.platform == "win32":
            import winsound
            winsound.MessageBeep(winsound.MB_ICONASTERISK)
        else:
            from PySide6.QtWidgets import QApplication
            QApplication.beep()
    except Exception:
        pass


def open_login(exe):
    """在项目文件夹打开一个新的命令行窗口运行这个工具，让用户自己登录。桌宠不碰账号。"""
    import subprocess, sys
    from pathlib import Path
    if not exe:
        return
    cwd = Path.cwd()
    if sys.platform == "win32":
        subprocess.Popen([exe], cwd=cwd, creationflags=subprocess.CREATE_NEW_CONSOLE)
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-a", "Terminal", exe], cwd=cwd)
    else:
        subprocess.Popen(["x-terminal-emulator", "-e", exe], cwd=cwd)
