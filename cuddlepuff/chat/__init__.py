"""chat 模块：常开的对话窗口，像常见的聊天软件：上面是对话（按时间往下排，满了滚动），下面是输入框。
- 左栏：一竖排 AI 头像（只列设置好能用的），点一下打勾/去勾：勾一个＝单聊，勾几个＝群聊；每段对话记住勾了谁。
  左栏底部小图标：换角色、状态试看、截图提问、设置、退出（发 avatar.set_character / avatar.set_state / ui.snip /
  ui.open_settings / app.quit）。
- 顶上：对话列表（每段显示标题和最后聊天的时间，点哪段回到哪段）、正在跟谁聊、新对话、简介（点开是作者作品和平台链接，chat/about.py；2026-12-12 替掉原来的「置顶」）
- 收 ui.open_chat（双击桌宠、右键“问一句”、截图提问、拖图片）打开窗口，可带一张图和预填文字
- 发 brain.ask / brain.stop / ui.permission_answer / chat.switched（换了一段对话，大脑据此重开会话、补上前情）；
  收 brain.ask（记下问题）、brain.delta（一段段显示）、brain.activity（在用的工具）、brain.permission（要你同意的操作）、
  brain.reply（这一轮结束）
- 窗口显示/隐藏时发 ui.chat_visible，开着时桌宠旁边就不再弹回答气泡
- 附件：+ 按钮、把文件拖进窗口、Ctrl+V 粘贴截图或文件
对话存在 data_dir/chats/<id>.json（每段最近 500 条），只在本机。"""
import json, re, time
from pathlib import Path
from cuddlepuff import bus, theme
from cuddlepuff.i18n import t

ONLINE_SKIN_URL = "https://www.runninghub.ai/zh-cn/ai-detail/2132006355690442753?inviteCode=aolwbd1n"   # Cuddlepuff Skin Maker（RunningHub，12-12 发布）


def open_online_skin():
    from PySide6.QtCore import QUrl
    from PySide6.QtGui import QDesktopServices
    QDesktopServices.openUrl(QUrl(ONLINE_SKIN_URL))

MAX_KEEP = 500
IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
CODE_RE = re.compile(r"```[^\n`]*\n(.*?)```", re.S)


# ---- 存取（不用 Qt，单独测试）----
def stamp(ts):
    return time.strftime("%Y-%m-%d %H:%M", time.localtime(ts))


def new_conversation():
    now = time.time()
    return {"id": time.strftime("%Y%m%d-%H%M%S", time.localtime(now)) + f"-{int(now * 1000) % 1000:03d}",
            "title": "", "created": now, "updated": now, "messages": []}


def title_of(conv):
    if conv.get("title"):
        return conv["title"]
    first = next((m.get("text", "") for m in conv.get("messages", []) if m.get("role") == "user"), "")
    first = " ".join(first.split())
    return (first[:28] + "…") if len(first) > 28 else first


def save_conv(folder, conv):
    if not conv.get("messages"):
        return                                   # 空对话不存，免得列表里一堆空白
    p = Path(folder) / f"{conv['id']}.json"; p.parent.mkdir(parents=True, exist_ok=True)
    conv = dict(conv, messages=conv["messages"][-MAX_KEEP:])
    tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps(conv, ensure_ascii=False, indent=1), encoding="utf-8"); tmp.replace(p)


def delete_conv(folder, cid):
    """删一段对话：不直接抹掉，挪进 folder/_deleted/（万一删错还能从那里找回）。"""
    src = Path(folder) / f"{cid}.json"
    if not src.exists():
        return False
    d = Path(folder) / "_deleted"; d.mkdir(parents=True, exist_ok=True)
    src.replace(d / src.name)
    return True


def load_conv(folder, cid):
    try:
        conv = json.loads((Path(folder) / f"{cid}.json").read_text(encoding="utf-8"))
        conv["messages"] = [m for m in conv.get("messages", []) if isinstance(m, dict) and m.get("role") in ("user", "agent")]
        return conv
    except (OSError, ValueError):
        return None


def load_ui(data_dir):
    """对话窗口记住的东西：字号倍数、静音、窗口位置和大小（geom = [x, y, w, h]）。存在 data_dir/chat_ui.json。"""
    try:
        d = json.loads((Path(data_dir) / "chat_ui.json").read_text(encoding="utf-8"))
        g = d.get("geom")
        geom = [int(v) for v in g] if isinstance(g, list) and len(g) == 4 else None
        return {"zoom": float(d.get("zoom", 1.0)), "muted": bool(d.get("muted", False)), "geom": geom}
    except (OSError, ValueError, TypeError, AttributeError):
        return {"zoom": 1.0, "muted": False, "geom": None}


def save_ui(data_dir, ui):
    try:
        Path(data_dir).mkdir(parents=True, exist_ok=True)
        (Path(data_dir) / "chat_ui.json").write_text(json.dumps(ui), encoding="utf-8")
    except OSError:
        pass


def list_convs(folder):
    """最近聊过的排在前面。"""
    out = []
    for p in Path(folder).glob("*.json"):
        c = load_conv(folder, p.stem)
        if c and c["messages"]:
            out.append({"id": c["id"], "title": title_of(c), "updated": c.get("updated", 0), "count": len(c["messages"])})
    return sorted(out, key=lambda x: x["updated"], reverse=True)


def migrate_old(data_dir, folder):
    """上一版只有一个 chat_current.json：搬成一段对话。"""
    old = Path(data_dir) / "chat_current.json"
    if not old.exists():
        return None
    try:
        msgs = json.loads(old.read_text(encoding="utf-8")).get("messages", [])
    except (OSError, ValueError):
        msgs = []
    conv = None
    if msgs:
        conv = new_conversation(); conv["messages"] = msgs
        conv["created"] = msgs[0].get("time", conv["created"]); conv["updated"] = msgs[-1].get("time", conv["updated"])
        save_conv(folder, conv)
    old.rename(old.with_suffix(".migrated"))
    return conv


IMG_EXT = (".png", ".jpg", ".jpeg", ".webp", ".gif", ".bmp")
MD_LINK_RE = re.compile(r"(!?)\[([^\]]*)\]\(\s*<?([^)<>]+?)>?\s*\)")
FILE_EXT = ("zip", "json", "md", "txt", "pdf", "docx", "xlsx", "csv", "mp4", "mov", "webm", "wav", "mp3", "safetensors",
            "h3kf", "py", "html", "psd")
BARE_FILE_RE = re.compile(r"(?<![(<\w/])([A-Za-z]:[\\/][^\s)`'\"<>|*?]+\.(?:" + "|".join(FILE_EXT) + r"))\b", re.I)
BARE_IMG_RE = re.compile(r"(?<![(<\w/])([A-Za-z]:[\\/][^\s)`'\"<>|*?]+\.(?:png|jpe?g|webp|gif|bmp))", re.I)


def local_path(target):
    """AI 回答里指向本机文件的写法（C:/x.png、/C:/x.png、file:///C:/x.png、<…>）→ 绝对路径；不是本机文件返回 None。"""
    t = target.strip().strip("<>").strip()
    if t.lower().startswith("file:"):
        t = re.sub(r"^file:/*", "", t, flags=re.I)
    t = t.lstrip("/") if re.match(r"^/+[A-Za-z]:[\\/]", t) else t
    if not re.match(r"^[A-Za-z]:[\\/]", t) and not t.startswith("/"):
        return None
    return str(Path(t))


def local_media(text):
    """AI 回答里的本机图片和文件：图片单独拿出来显示成缩略图（不管它写成图片还是只写了链接），
    其他本机文件（计划包、文档、视频……）单独列出来；文件链接改成 file:/// 网址。
    返回 (改好的文字, [图片路径], [其他文件路径])；每个都配“打开”“打开所在文件夹”按钮。"""
    images, files = [], []
    def add(p):
        if p not in images:
            images.append(p)
    def add_file(p):
        if p not in files and p not in images:
            files.append(p)
    def repl(m):
        bang, label, target = m.groups()
        p = local_path(target)
        if p is None:
            return m.group(0)
        if p.lower().endswith(IMG_EXT):
            add(p)
            if bang:
                return ""                                   # 图片本身在下面单独显示
        else:
            add_file(p)
        try:
            return f"[{label or Path(p).name}]({Path(p).as_uri()})"
        except ValueError:                                  # 不是完整的绝对路径：原样留着
            return m.group(0)
    text = MD_LINK_RE.sub(repl, text)
    for m in BARE_IMG_RE.finditer(text):
        add(str(Path(m.group(1))))
    for m in BARE_FILE_RE.finditer(text):
        add_file(str(Path(m.group(1))))
    return text, images, files


def show_in_folder(path):
    """在资源管理器（Mac 是访达）里打开文件所在的文件夹，并选中这个文件。"""
    import os, subprocess, sys
    p = str(Path(path))
    try:
        if os.name == "nt":
            subprocess.Popen(["explorer", "/select,", p])
        elif sys.platform == "darwin":
            subprocess.Popen(["open", "-R", p])
        else:
            subprocess.Popen(["xdg-open", str(Path(p).parent)])
    except OSError:
        pass


def split_code(text):
    """把回答拆成 [("text", …), ("code", …)]，代码块单独显示、单独复制。"""
    parts, pos = [], 0
    for m in CODE_RE.finditer(text):
        if m.start() > pos:
            parts.append(("text", text[pos:m.start()]))
        parts.append(("code", m.group(1).rstrip("\n")))
        pos = m.end()
    if pos < len(text):
        parts.append(("text", text[pos:]))
    return [p for p in parts if p[1].strip()] or [("text", text)]


_QUOTA = ("429", "rate limit", "rate_limit", "quota", "usage limit", "insufficient", "credit balance",
          "exceeded", "too many requests", "余额", "额度", "用量")   # i18n-ok 认错误信息，不是界面文字
_OFFLINE = ("connection refused", "econnrefused", "timed out", "timeout", "could not connect", "failed to connect",
            "name or service not known", "getaddrinfo", "network is unreachable", "连接")   # i18n-ok 同上


def problem_of(text):
    """AI 回的出错信息里认两类：额度用完 / 太频繁（quota），连不上（offline）；认不出返回空。"""
    low = (text or "").lower()
    if any(k in low for k in _QUOTA):
        return "quota"
    if any(k in low for k in _OFFLINE):
        return "offline"
    return ""


def create(data_dir, recorder=None, agents=None, default_target=None, characters=(), avatar_choices=None, voice_choices=None, skill_lib=None):   # i18n-fresh：窗口里的文字换语言时由 _retranslate 当场换
    """agents() 返回能用的 AI [{id, name, label}]；default_target() 返回新对话默认勾谁（档案 id）；
    characters：[(语言文件里的名字键, 角色文件夹名)]。chat 不认识设置模块，都由组装处传进来。"""
    agents = agents or (lambda: [])
    avatar_choices = avatar_choices or (lambda: [])   # 自带角色头像：[(角色名, 图路径)]
    voice_choices = voice_choices or (lambda: [])     # 能选的声音：[(声音代号, 名字)]，由组装处给
    default_target = default_target or (lambda: "")
    from PySide6.QtCore import Qt, QTimer, QObject, Signal
    from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QScrollArea, QFrame,
                                   QApplication, QMenu)
    from PySide6.QtGui import QPixmap
    from cuddlepuff.chat.ring import Ring
    from cuddlepuff.chat.textview import GrowingInput, ScrollBox, WrapText
    folder = Path(data_dir) / "chats"
    paste_dir = Path(data_dir) / "pasted"

    class Input(GrowingInput):
        def keyPressEvent(self, e):
            # 通用做法：回车发送，Shift+回车换行（输入法正在选字时回车不会到这里）
            if e.key() in (Qt.Key_Return, Qt.Key_Enter) and not (e.modifiers() & Qt.ShiftModifier):
                win.send(); return
            super().keyPressEvent(e)

        def canInsertFromMimeData(self, md):
            return md.hasImage() or md.hasUrls() or super().canInsertFromMimeData(md)

        def insertFromMimeData(self, md):        # Ctrl+V：截图、文件变成附件；文字照常粘贴
            if win.take_mime(md):
                return
            super().insertFromMimeData(md)

    class Message(QFrame):
        """一条消息：谁 · 日期时间 · 复制；正文按 Markdown 排版，代码块单独一格带复制。"""
        def __init__(self, m):
            super().__init__(); self.m = m; self.streaming = False
            self.setObjectName("msg_user" if m["role"] == "user" else "msg_agent")
            v = QVBoxLayout(self); v.setContentsMargins(12, 8, 12, 8); v.setSpacing(4)
            top = QHBoxLayout()
            self.face = QLabel(); self.face.setFixedSize(20, 20); top.addWidget(self.face)    # 谁说的：小头像
            self.who = QLabel(); self.who.setObjectName("muted"); top.addWidget(self.who); top.addStretch()
            self.rd = QPushButton(self); self.rd.setObjectName("link")      # 重读：用这家的声音再念一遍（只有 AI 的回复有）
            self.rd.clicked.connect(lambda: bus.publish("ui.replay", agent_id=self.m.get("agent_id", ""),
                                                        turn_id=self.m.get("turn_id", ""), text=self.m.get("text", "")))
            top.addWidget(self.rd); self.rd.setVisible(m["role"] == "agent")   # 先放进排版再设可见：没主人的按钮 setVisible(True) 会自己变成一个小窗口闪（2026-12-12 用户）
            self.cp = QPushButton(); self.cp.setObjectName("link"); self.cp.clicked.connect(lambda: self.copy(self.m.get("text", ""), self.cp))
            top.addWidget(self.cp); v.addLayout(top)
            if m.get("image"):
                pic = QLabel(); pm = QPixmap(m["image"])
                if not pm.isNull():
                    pic.setPixmap(pm.scaled(260, 140, Qt.KeepAspectRatio, Qt.SmoothTransformation)); v.addWidget(pic)
            self.parts = QVBoxLayout(); self.parts.setSpacing(6); v.addLayout(self.parts)
            self.activity = WrapText(name="muted")
            self.activity.hide(); v.addWidget(self.activity)
            self.perm = QWidget(); self.perm.hide(); pv = QVBoxLayout(self.perm); pv.setContentsMargins(0, 4, 0, 0)
            self.perm_q = WrapText(name="h2"); pv.addWidget(self.perm_q)
            self.perm_row = QHBoxLayout(); pv.addLayout(self.perm_row); v.addWidget(self.perm)
            self.live = None
            self.refresh()

        def _clear_parts(self):
            while self.parts.count():
                w = self.parts.takeAt(0).widget()
                if w is not None:
                    w.hide(); w.setParent(None); w.deleteLater()

        def _text_label(self, text):
            return WrapText(text, markdown=True)

        def _file_buttons(self, path):
            """“打开”（系统默认程序）和“打开所在文件夹”（在资源管理器里选中它）。"""
            from PySide6.QtGui import QDesktopServices
            from PySide6.QtCore import QUrl
            row = QHBoxLayout(); row.setSpacing(6)
            op = QPushButton(t("chat.open_file")); op.setObjectName("small")
            op.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
            fd = QPushButton(t("chat.open_folder")); fd.setObjectName("small")
            fd.clicked.connect(lambda: show_in_folder(path))
            ok = Path(path).exists(); op.setEnabled(ok); fd.setEnabled(Path(path).parent.exists())
            row.addWidget(op); row.addWidget(fd); row.addStretch()
            return row

        def _image_box(self, path):
            from PySide6.QtGui import QPixmap, QDesktopServices
            from PySide6.QtCore import QUrl
            box = QWidget(); v = QVBoxLayout(box); v.setContentsMargins(0, 4, 0, 4); v.setSpacing(4)
            pm = QPixmap(path)
            if pm.isNull():                       # 文件不在了 / 打不开：只写一行路径
                v.addWidget(WrapText(path, name="muted"))
            else:
                btn = QPushButton(); btn.setObjectName("link"); btn.setCursor(Qt.PointingHandCursor)
                thumb = pm.scaledToWidth(min(320, pm.width()), Qt.SmoothTransformation)
                btn.setIcon(thumb); btn.setIconSize(thumb.size()); btn.setFixedSize(thumb.size())
                btn.setToolTip(path)
                btn.clicked.connect(lambda: QDesktopServices.openUrl(QUrl.fromLocalFile(path)))
                v.addWidget(btn)
            v.addLayout(self._file_buttons(path))
            return box

        def _file_row(self, path):
            box = QWidget(); v = QVBoxLayout(box); v.setContentsMargins(0, 4, 0, 4); v.setSpacing(4)
            v.addWidget(WrapText("📄 " + path, name="muted"))   # i18n-ok 图标符号，不是文字
            v.addLayout(self._file_buttons(path))
            return box

        def _code_box(self, code):
            box = QFrame(); box.setObjectName("code"); bv = QVBoxLayout(box); bv.setContentsMargins(10, 6, 10, 8)
            row = QHBoxLayout(); row.addStretch()
            cp = QPushButton(t("chat.copy_code")); cp.setObjectName("link")
            cp.clicked.connect(lambda: self.copy(code, cp, "chat.copy_code")); row.addWidget(cp); bv.addLayout(row)
            bv.addWidget(WrapText(code, name="codetext"))   # 等宽字体见主题
            return box

        def refresh(self):
            who = t("chat.you") if self.m["role"] == "user" else (self.m.get("agent") or t("chat.agent"))   # 标出是谁答的
            self.who.setText(f"{who} · {stamp(self.m['time'])}"); self.cp.setText(t("chat.copy")); self.rd.setText(t("chat.replay"))
            self.rd.setEnabled(bool(self.m.get("text")) and not self.streaming)
            pm = None
            if self.m["role"] == "agent":
                av = next((a.get("avatar") for a in agents() if a["id"] == self.m.get("agent_id")), "")
                pm = theme.round_pixmap(av, 20) if av else None
            self.face.setVisible(pm is not None)
            if pm is not None:
                self.face.setPixmap(pm)
            self._clear_parts(); self.live = None
            text = self.m.get("text") or ""
            if not text:
                self.live = self._text_label(t("bubble.thinking")); self.parts.addWidget(self.live); return
            if self.streaming:                    # 回答还在写：一整格先显示，写完再拆出代码块
                self.live = self._text_label(text); self.parts.addWidget(self.live); return
            text, images, files = local_media(text)
            for kind, chunk in split_code(text):
                self.parts.addWidget(self._code_box(chunk) if kind == "code" else self._text_label(chunk))
            for p in images:                      # 回答里提到的本机图片：缩略图 + 打开 / 打开所在文件夹
                self.parts.addWidget(self._image_box(p))
            for p in files:                       # 其他本机文件（计划包等）：文件名 + 打开 / 打开所在文件夹
                self.parts.addWidget(self._file_row(p))

        def append(self, text):
            self.m["text"] += text
            if self.live is None or not self.streaming:
                self.streaming = True; self.refresh()
            else:
                self.live.setText(self.m["text"])

        def copy(self, text, btn, key="chat.copy"):
            QApplication.clipboard().setText(text)
            btn.setText(t("bubble.copied")); QTimer.singleShot(1500, lambda: btn.setText(t(key)))

    class ChatWindow(QWidget):
        def __init__(self):
            super().__init__(None, Qt.Window)
            self.ui = load_ui(data_dir)     # 记住的：字号、静音、位置和大小
            self.setObjectName("plain"); self.setStyleSheet(self.qss())
            theme.place_window(self, self.ui.get("geom"), (540, 660), top_margin=32)   # 上次的位置宽窄，挪进屏幕里
            self._geom_timer = QTimer(self); self._geom_timer.setSingleShot(True); self._geom_timer.setInterval(600)
            self._geom_timer.timeout.connect(self.save_geom)
            self.setAcceptDrops(True)
            self.memory = {}; self.rings = {}      # 记忆进度：agent_id -> 百分比；agent_id -> (圈, 头像按钮, 提示)
            self.live = {}                 # 正在回答的那几条：(agent_id, turn_id) -> Message
            self.frames = {}               # 这次打开后各家各问的那几格（群聊几轮同一问会有好几格）：(agent_id, turn_id) -> [Message]
            self.lit = {}                  # 正在念、亮着的那一格：(agent_id, turn_id) -> Message
            self.problems = {}             # 出过问题的 AI：agent_id -> "quota" / "offline"（下次答好了就清掉）
            self.models = {}               # 各家能换的模型 / 思考深度（大脑问来的）：agent_id -> [选项]
            self.busy = False
            self.image = ""; self.files = []
            outer = QHBoxLayout(self); outer.setContentsMargins(0, 0, 0, 0); outer.setSpacing(0)
            # ---- 左栏：AI 头像（可勾选）+ 底部小图标 ----
            self.rail = QFrame(); self.rail.setObjectName("rail"); self.rail.setFixedWidth(78)
            rv = QVBoxLayout(self.rail); rv.setContentsMargins(12, 14, 12, 14); rv.setSpacing(10)
            self.avatars = QVBoxLayout(); self.avatars.setSpacing(2); rv.addLayout(self.avatars); rv.addStretch()
            self.icons = []
            for glyph, key, fn in (("🎭", "menu.characters", self.menu_characters), ("👀", "menu.state_preview", self.menu_states),
                                   ("✂", "menu.snip", lambda: bus.publish("ui.snip")),
                                   ("⚙", "menu.settings", lambda: bus.publish("ui.open_settings")),
                                   ("⏻", "menu.quit", lambda: bus.publish("app.quit"))):
                b = QPushButton(glyph); b.setObjectName("railicon"); b.setFixedSize(48, 40); b.clicked.connect(fn)
                b._key = key; rv.addWidget(b, 0, Qt.AlignHCenter); self.icons.append(b)
            outer.addWidget(self.rail)
            main = QWidget(); v = QVBoxLayout(main); v.setContentsMargins(12, 10, 12, 12); outer.addWidget(main, 1)
            head = QHBoxLayout()
            self.list_btn = QPushButton(); self.list_btn.setObjectName("small"); self.list_btn.clicked.connect(self.show_list)
            head.addWidget(self.list_btn)
            self.title = QLabel(); self.title.setObjectName("h2"); self.title.setMinimumWidth(60); head.addWidget(self.title, 1)
            self.pill = QLabel(); self.pill.setObjectName("pill"); head.addWidget(self.pill)
            # 群聊模式状态栏（2026-12-15 用户定）：只显示“讨论中 / 执行中”，不能点；靠用户说的话切换（见 send）。按对话记住。
            self.mode_lbl = QLabel(); self.mode_lbl.setObjectName("pill"); head.addWidget(self.mode_lbl)      # 正在跟谁聊
            self.new_btn = QPushButton(); self.new_btn.setObjectName("small"); self.new_btn.clicked.connect(self.new_chat)
            head.addWidget(self.new_btn)
            self.smaller = QPushButton(); self.smaller.setObjectName("small"); self.smaller.clicked.connect(lambda: self.zoom_by(-1))
            self.bigger = QPushButton(); self.bigger.setObjectName("small"); self.bigger.clicked.connect(lambda: self.zoom_by(1))
            head.addWidget(self.smaller); head.addWidget(self.bigger)
            self.mute = QPushButton(); self.mute.setCheckable(True); self.mute.setObjectName("small")   # 只是桌宠不出声
            self.mute.setChecked(bool(self.ui.get("muted")))
            self.mute.toggled.connect(self.set_muted); head.addWidget(self.mute)
            self.skills_btn = QPushButton(); self.skills_btn.setObjectName("small")   # 技能库（2026-12-15 用户）：勾选所有对话共用
            self.skills_btn.clicked.connect(self.show_skills); self.skills_btn.setVisible(skill_lib is not None); head.addWidget(self.skills_btn)
            self.about = QPushButton(); self.about.setObjectName("small")
            self.about.clicked.connect(self.show_about); head.addWidget(self.about); v.addLayout(head)
            self.area = QScrollArea(); self.area.setWidgetResizable(True); self.area.setFrameShape(QFrame.NoFrame)
            self.area.viewport().installEventFilter(self)          # Ctrl＋滚轮调字号
            # 跟着最新：停在最底下时，内容一变长（新消息、回答一段段来、整段回答到了）就自动往下滚；
            # 用户自己往上翻了就不打扰，翻回底部又接着跟。
            self.follow = True
            sb = self.area.verticalScrollBar()
            sb.valueChanged.connect(lambda v: setattr(self, "follow", v >= sb.maximum() - 40))
            sb.rangeChanged.connect(lambda lo, hi: sb.setValue(hi) if self.follow else None)
            box = ScrollBox(); self.list = QVBoxLayout(box); self.list.setSpacing(8); self.list.addStretch()   # 不留底下的空白（见 ScrollBox）
            self.area.setWidget(box); v.addWidget(self.area, 1)
            self.pic_row = QHBoxLayout(); self.pic = QLabel(); self.files_lbl = QLabel(); self.files_lbl.setObjectName("muted")
            self.files_lbl.setWordWrap(True)
            self.pic_x = QPushButton("×"); self.pic_x.setObjectName("link")
            self.pic_x.clicked.connect(lambda: (self.set_image(""), self.set_files([])))
            self.pic_row.addWidget(self.pic); self.pic_row.addWidget(self.files_lbl, 1); self.pic_row.addWidget(self.pic_x)
            v.addLayout(self.pic_row)
            # ---- 底下：圆角长条输入框（+ / 输入 / 🎤 / 停止 / 发送）----
            bar = QFrame(); bar.setObjectName("inputbar"); row = QHBoxLayout(bar); row.setContentsMargins(8, 6, 8, 6)
            self.plus = QPushButton("+"); self.plus.setObjectName("round"); self.plus.setFixedSize(36, 36)
            self.plus.clicked.connect(self.pick_files); row.addWidget(self.plus, 0, Qt.AlignBottom)
            self.input = Input(); row.addWidget(self.input, 1)
            self.mic = QPushButton("🎤"); self.mic.setObjectName("round"); self.mic.setFixedSize(36, 36)
            self.mic.clicked.connect(self.toggle_mic); self.mic.setVisible(recorder is not None); row.addWidget(self.mic, 0, Qt.AlignBottom)
            self.stop_btn = QPushButton(); self.stop_btn.setObjectName("soft"); self.stop_btn.setEnabled(False)
            self.reading = set()                # 正在朗读的段 (agent_id, turn_id)：念着也能按停止
            self.stop_btn.clicked.connect(lambda: (self.stop_btn.setEnabled(False), bus.publish("brain.stop")))
            row.addWidget(self.stop_btn, 0, Qt.AlignBottom)
            self.send_btn = QPushButton(); self.send_btn.setObjectName("primary"); self.send_btn.clicked.connect(self.send)
            row.addWidget(self.send_btn, 0, Qt.AlignBottom); v.addWidget(bar)
            self.hint = QLabel(); self.hint.setObjectName("muted"); v.addWidget(self.hint)

            class _Sig(QObject):
                got = Signal(str); err = Signal(str)
            self.sig = _Sig(self); self.sig.got.connect(self._heard); self.sig.err.connect(self._heard_err)

            # 打开上次那段对话（上一版的单个文件先搬过来）
            migrated = migrate_old(data_dir, folder)
            last = None
            try:
                last = (folder / "_current.txt").read_text(encoding="utf-8").strip()
            except OSError:
                pass
            conv = load_conv(folder, last) if last else None
            if conv is None and migrated is not None:
                conv = migrated
            self.conv = conv or new_conversation()
            self.show_conv()
            self.set_files([]); self.set_image(""); self.refresh_rail(); self._retranslate()
            self.tell_brain()          # 桌宠重开：上次那段对话的记录交给大脑（之前漏了，重开后 AI 们全忘了）

        # ---- 外观 ----
        def set_title(self):                    # 标题太长就截断，不挤掉旁边的按钮
            full = title_of(self.conv) or t("chat.title")
            self.title.setToolTip(full)
            self.title.setText(self.title.fontMetrics().elidedText(full, Qt.ElideRight, max(80, self.title.width() - 4)))

        def resizeEvent(self, e):
            super().resizeEvent(e); self.set_title(); self.input.fit()
            if self.isVisible(): self._geom_timer.start()

        def moveEvent(self, e):
            super().moveEvent(e)
            if self.isVisible(): self._geom_timer.start()

        def save_geom(self):                     # 拖动、拉大小停下 0.6 秒后存一次；藏起来时也存
            if self.isVisible() and not (self.isMinimized() or self.isMaximized()):
                self.ui["geom"] = theme.window_rect(self); save_ui(data_dir, self.ui)

        def _retranslate(self, *_, **__):
            self.setWindowTitle(t("chat.title")); self.set_title()
            self.about.setText(t("chat.about"))
            self.skills_btn.setText(t("skills.button"))
            self.mode_lbl.setText(t("chat.mode_discuss") if self.mode() == "discuss" else t("chat.mode_work"))
            self.mode_lbl.setToolTip(t("chat.mode_tip"))
            self.mute.setText(t("chat.speak_off") if self.mute.isChecked() else t("chat.speak_on"))
            self.mute.setToolTip(t("chat.speak_tip"))
            self.smaller.setText(t("chat.font_smaller")); self.smaller.setToolTip(t("chat.font_tip"))
            self.bigger.setText(t("chat.font_bigger")); self.bigger.setToolTip(t("chat.font_tip"))
            self.list_btn.setText(t("chat.list")); self.new_btn.setText(t("chat.new"))
            self.hint.setText(t("chat.hint")); self.send_btn.setText(t("ask.send")); self.stop_btn.setText(t("bubble.stop"))
            self.mic.setToolTip(t("ask.mic_tip")); self.plus.setToolTip(t("chat.attach"))
            for b in self.icons:
                b.setToolTip(t(b._key))
            self.refresh_rail()
            for i in range(self.list.count()):
                w = self.list.itemAt(i).widget()
                if isinstance(w, Message):
                    w.refresh()

        def restyle(self, *_, **__):
            self.setStyleSheet(self.qss())

        def qss(self):
            return theme.window_qss()                     # 文字大小跟全局（设置里统一调）

        def zoom_by(self, step):            # 一步 10%，最小 80%，最大 250%；改的是全部窗口的字（用户 2026-12-11 定：统一）
            z = round(min(theme.SCALE_MAX, max(theme.SCALE_MIN, theme.scale() + 0.1 * step)), 1)
            if z != theme.scale():
                bus.publish("ui.text_scale", scale=z)

        def eventFilter(self, obj, e):
            from PySide6.QtCore import QEvent
            if e.type() == QEvent.Wheel and e.modifiers() & Qt.ControlModifier:
                self.zoom_by(1 if e.angleDelta().y() > 0 else -1); return True
            return super().eventFilter(obj, e)

        def set_muted(self, on):
            self.ui["muted"] = on; save_ui(data_dir, self.ui)
            bus.publish("ui.mute", on=on); self._retranslate()

        def show_skills(self):
            from cuddlepuff.chat import skills_ui
            skills_ui.build_pick(self, skill_lib).exec()

        def show_about(self):
            from cuddlepuff.chat import about
            about.open_dialog(self)

        # ---- 左栏：谁在聊 ----
        def targets(self):
            ids = {a["id"] for a in agents()}
            tg = [x for x in self.conv.get("targets", []) if x in ids]   # 只认侧边栏勾的（2026-12-12：设置里“正在用”不再决定找谁）
            if not tg and "targets" not in self.conv:   # 新对话：组装处给了预选才预勾（桌宠本体不给），不再自动勾第一个
                d = default_target()
                tg = [d] if d in ids else []
            return tg

        def mode(self):
            return "discuss" if self.conv.get("mode") == "discuss" else "work"

        def lead(self):
            ld = self.conv.get("lead", "")
            return ld if ld in self.targets() else ""     # 群聊开头要用户自己选（不同用户订阅的 AI 不同）

        def set_mode(self, mode):
            self.conv["mode"] = mode
            self.save(); self._retranslate(); self.refresh_rail()

        def mode_from_words(self, text):
            """按用户的话切模式：说了“讨论一下”之类切讨论，说了“就按这个做”之类切执行；两种都有，看谁在后面。"""
            low = text.lower()
            def last(words):
                return max((low.rfind(w.lower()) for w in words.split("|") if w), default=-1)
            d, w = last(t("chat.discuss_words")), last(t("chat.work_words"))
            if d < 0 and w < 0:
                return self.mode()
            return "discuss" if d > w else "work"

        def set_lead(self, aid):
            self.conv["lead"] = aid
            self.save(); self.refresh_rail()

        def choose_lead(self):
            """群聊还没选领头：弹个小菜单问一句，选了就记在这段对话里。"""
            tg = self.targets(); names = {a["id"]: a["name"] for a in agents() if a["id"] in tg}
            m = QMenu(self); m.setStyleSheet(self.qss())
            m.addAction(t("chat.pick_lead")).setEnabled(False)
            picked = {}
            for aid in tg:
                m.addAction(names.get(aid, aid), lambda a=aid: picked.setdefault("id", a))
            m.exec(self.send_btn.mapToGlobal(self.send_btn.rect().topLeft()))
            if picked.get("id"):
                self.set_lead(picked["id"])
            return picked.get("id", "")

        def toggle(self, aid):
            tg = self.targets()
            tg = [x for x in tg if x != aid] if aid in tg else tg + [aid]
            self.conv["targets"] = tg
            self.refresh_rail(); self.save()

        def refresh_rail(self):
            while self.avatars.count():
                w = self.avatars.takeAt(0).widget()
                if w is not None:
                    w.hide(); w.setParent(None); w.deleteLater()
            self.rings = {}
            tg = self.targets(); lst = agents(); lead = self.lead()
            for a in lst:
                b = QPushButton((a["name"] or "?")[:1].upper()); b.setObjectName("avatar"); b.setCheckable(True)
                b.setFixedSize(52, 52); b.setChecked(a["id"] in tg)
                pm = theme.round_pixmap(a.get("avatar"), 44) if a.get("avatar") else None
                if pm is not None:                         # 选了头像（C娘、自己的图）就显示头像
                    b.setText(""); b.setIcon(pm); b.setIconSize(pm.size())
                b.setContextMenuPolicy(Qt.CustomContextMenu)    # 右键：换头像
                b.customContextMenuRequested.connect(lambda _pos, i=a["id"], btn=b: self.avatar_menu(i, btn))
                prob = self.problems.get(a["id"], "")        # 额度用完 / 连不上：头像标红，提醒换人，不自动换
                tip = a["label"] + "\n" + (t(f"chat.problem_{prob}") if prob else t("chat.tick_hint"))
                b.setToolTip(tip)
                if a.get("local"):                           # 本地模型（Strata）：外圈是记忆进度；勾没勾看右下角的小勾
                    b.setProperty("ring", True)
                    self.rings[a["id"]] = (Ring(b), b, tip)
                    self.show_memory(a["id"])
                b.clicked.connect(lambda _=False, i=a["id"]: self.toggle(i))
                tick = QLabel("✓", b); tick.setObjectName("tick"); tick.setAlignment(Qt.AlignCenter)
                tick.setGeometry(32, 32, 20, 20); tick.setVisible(a["id"] in tg)
                tick.setAttribute(Qt.WA_TransparentForMouseEvents)
                if prob:
                    bad = QLabel("!", b); bad.setObjectName("tick"); bad.setAlignment(Qt.AlignCenter)
                    bad.setGeometry(0, 0, 20, 20); bad.setStyleSheet("background:#d33;color:white;border-radius:10px;")
                    bad.setAttribute(Qt.WA_TransparentForMouseEvents)
                self.avatars.addWidget(b, 0, Qt.AlignHCenter)
                shown = ("★" + a["name"]) if (len(tg) > 1 and a["id"] == lead) else a["name"]   # 领头带 ★
                nm = QLabel(shown); nm.setObjectName("avatarname"); nm.setAlignment(Qt.AlignCenter)
                nm.setFixedWidth(64)
                nm.setText(nm.fontMetrics().elidedText(shown, Qt.ElideRight, 62))
                self.avatars.addWidget(nm, 0, Qt.AlignHCenter)
            if not lst:
                b = QPushButton("!"); b.setObjectName("avatar"); b.setFixedSize(52, 52); b.setToolTip(t("chat.no_agents"))
                b.clicked.connect(lambda: bus.publish("ui.open_settings")); self.avatars.addWidget(b, 0, Qt.AlignHCenter)
            names = [a["name"] for a in lst if a["id"] in tg]
            group = len(names) > 1
            self.pill.setText(" · ".join(("★" + a["name"]) if (group and a["id"] == lead) else a["name"]
                                         for a in lst if a["id"] in tg)); self.pill.setVisible(bool(names))
            self.mode_lbl.setVisible(group)
            if not names:
                ph = t("chat.no_agents") if not lst else t("chat.pick_someone")
            elif len(names) == 1:
                ph = t("chat.to_one", name=names[0])
            elif self.mode() == "discuss":
                ph = t("chat.to_discuss", names=", ".join(names))
            elif not lead:
                ph = t("chat.pick_lead")
            else:
                ph = t("chat.to_lead", name=next((a["name"] for a in lst if a["id"] == lead), names[0]))
            self.input.setPlaceholderText(ph)

        def on_memory(self, agent_id, percent, **_):
            self.memory[agent_id] = percent; self.show_memory(agent_id)

        def show_memory(self, aid):
            if aid in self.rings:
                ring, btn, tip = self.rings[aid]; n = self.memory.get(aid, 0)
                ring.set(n); btn.setToolTip(tip + "\n" + t("memory.percent", n=n))

        def avatar_menu(self, aid, btn):
            m = QMenu(self); m.setStyleSheet(self.qss())
            m.addAction(t("avatar.letter"), lambda: bus.publish("ui.set_avatar", agent_id=aid, choice=""))
            for name, icon in avatar_choices():
                pm = theme.round_pixmap(icon, 24)
                act = m.addAction(t(f"char.{name}"), lambda n=name: bus.publish("ui.set_avatar", agent_id=aid, choice="char:" + n))
                if pm is not None:
                    act.setIcon(pm)
            def from_file():
                from PySide6.QtWidgets import QFileDialog
                f, _ = QFileDialog.getOpenFileName(self, t("avatar.pick"), "", "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
                if f:
                    bus.publish("ui.set_avatar", agent_id=aid, choice="file:" + f)
            m.addAction(t("avatar.pick"), from_file)
            if aid in self.targets() and len(self.targets()) > 1 and aid != self.lead():   # 群聊里可以换领头
                m.addSeparator()
                m.addAction(t("chat.set_lead"), lambda: self.set_lead(aid))
            if next((a.get("local") for a in agents() if a["id"] == aid), False):   # 本地模型：让它把显存腾出来给 ComfyUI（2026-12-15 用户）
                m.addSeparator()
                m.addAction(t("vram.free"), lambda: bus.publish("ui.free_vram", agent_id=aid))
            m.addSeparator()                                  # 只清这一家的记忆，别家和聊天记录不动（2026-12-16 用户）
            m.addAction(t("memory.clear"), lambda: bus.publish("ui.clear_memory", agent_id=aid))
            self.model_menu(m, aid)
            choices = voice_choices()
            if choices:                               # 声音：选了就念一句试听
                m.addSeparator()
                vm = m.addMenu(t("voice.menu")); vm.setStyleSheet(self.qss())
                cur = next((a.get("voice", "") for a in agents() if a["id"] == aid), "")
                for code, name in choices:
                    act = vm.addAction(name, lambda c=code: (bus.publish("ui.set_voice", agent_id=aid, voice=c),
                                                            bus.publish("speech.preview", voice=c)))
                    act.setCheckable(True); act.setChecked(code == cur)
                vm.addSeparator()
                vm.addAction(t("voice.clone_new"), lambda: bus.publish("ui.clone_voice", agent_id=aid))
            m.exec(btn.mapToGlobal(btn.rect().topRight()))

        def model_menu(self, m, aid):
            """右键菜单里的“模型”（和这家报上来的“思考深度”）：点一下就换，下一句起生效。普通命令行接法没有这一项。"""
            opts = self.models.get(aid)
            if opts is None:                           # 还没问过：去问，这次先显示“正在读取”
                bus.publish("ui.list_models", agent_id=aid)
                m.addSeparator(); a = m.addAction(t("model.loading")); a.setEnabled(False); return
            for o in opts:
                if not o.get("choices"):
                    continue
                m.addSeparator()
                sub = m.addMenu(t("model.menu") if o.get("category") == "model" else (o.get("name") or o["id"]))
                sub.setStyleSheet(self.qss())
                for val, name in o["choices"]:
                    act = sub.addAction(name, lambda v=val, cid=o["id"]: self.pick_model(aid, cid, v))
                    act.setCheckable(True); act.setChecked(val == o.get("current"))

        def pick_model(self, aid, config_id, value):
            for o in self.models.get(aid) or []:
                if o["id"] == config_id:
                    o["current"] = value
            bus.publish("ui.set_model", agent_id=aid, config_id=config_id, value=value)

        def on_models(self, agent_id, options):
            self.models[agent_id] = options

        def refresh_all(self, **_):              # 名字、头像变了：左栏和每条消息的小头像都重画
            self.refresh_rail()
            for i in range(self.list.count()):
                w = self.list.itemAt(i).widget()
                if isinstance(w, Message) and not w.streaming:
                    w.refresh()

        def menu_characters(self):
            m = QMenu(self); m.setStyleSheet(self.qss())
            for key, name in (characters() if callable(characters) else characters):   # 可以是函数：每次打开现列（导入的形象马上出现）
                m.addAction(t(key), lambda n=name: bus.publish("avatar.set_character", name=n))
            m.addSeparator()                   # 导入形象（2026-12-12）：选 See-through 拆好的 PSD 或 zip，组装处去导入
            m.addAction(t("skin.import"), lambda: bus.publish("ui.import_skin"))
            # 在线生成形象（12-12）：RunningHub 上的 Cuddlepuff Skin Maker，带邀请码；生成的 zip 用上面「导入形象」导入
            m.addAction(t("skin.online"), open_online_skin)
            m.exec(self.icons[0].mapToGlobal(self.icons[0].rect().topRight()))

        def menu_states(self):
            m = QMenu(self); m.setStyleSheet(self.qss())
            for name in ("idle", "working", "done", "error"):
                m.addAction(t(f"state.{name}"), lambda n=name: bus.publish("avatar.set_state", state=n))
            m.addSeparator()                   # 随机小动作也能在这里直接试看
            for name in ("tilt", "look", "sway", "stretch", "yawn", "wave", "tap"):
                m.addAction(t(f"act.{name}"), lambda n=name: bus.publish("avatar.act", name=n))
            m.exec(self.icons[1].mapToGlobal(self.icons[1].rect().topRight()))

        # ---- 对话：新建、列表、切换 ----
        def show_conv(self):
            self.frames = {}; self.lit = {}
            QTimer.singleShot(0, self.to_bottom)       # 换到另一段对话：也停在最新一条
            while self.list.count() > 1:
                w = self.list.takeAt(0).widget()
                if w is not None:
                    w.hide(); w.setParent(None); w.deleteLater()
            for m in self.conv["messages"]:
                self.add_widget(m)
            try:
                folder.mkdir(parents=True, exist_ok=True)
                (folder / "_current.txt").write_text(self.conv["id"], encoding="utf-8")
            except OSError:
                pass
            self.set_title()

        def switch_to(self, conv):
            if self.busy or self.reading:
                bus.publish("brain.stop")
            self.save()
            self.live = {}
            self.conv = conv; self.show_conv(); self.refresh_rail(); self.set_busy(False)
            self.tell_brain()

        def tell_brain(self):
            """把这段对话的记录交给大脑（换对话时、桌宠刚打开时）：AI 们接着这段聊，不会忘了前面定的事。"""
            hist = [{"role": m["role"], "text": m.get("text", ""), "agent": m.get("agent", ""), "agent_id": m.get("agent_id", ""),
                     "time": m.get("time"), "tools": m.get("tools") or []}   # 时间、动作：交接卡和补给新 AI 的记录里要带（2026-12-15）
                    for m in self.conv["messages"] if not m.get("error") and m.get("text")]
            bus.publish("chat.switched", history=hist)

        def new_chat(self):
            if not self.conv["messages"]:
                return
            self.switch_to(new_conversation())

        def show_list(self):
            """对话列表：一个能上下滚的小窗，每段一行（点一下打开），右边一个删除按钮（问一下再删）。"""
            from PySide6.QtWidgets import QFrame, QScrollArea, QWidget, QMessageBox
            k = theme.scale()
            pop = QFrame(self, Qt.Popup); pop.setObjectName("plain"); pop.setStyleSheet(self.qss())
            outer = QVBoxLayout(pop); outer.setContentsMargins(8, 8, 8, 8)
            area = QScrollArea(); area.setWidgetResizable(True); area.setFrameShape(QFrame.NoFrame); outer.addWidget(area)
            inner = QWidget(); rows = QVBoxLayout(inner); rows.setContentsMargins(0, 0, 0, 0); rows.setSpacing(4)
            area.setWidget(inner)
            def fill():
                while rows.count():
                    w = rows.takeAt(0).widget()
                    if w is not None:
                        w.hide(); w.setParent(None); w.deleteLater()
                items = list_convs(folder)
                if not items:
                    lb = QLabel(t("chat.no_history")); lb.setObjectName("muted"); rows.addWidget(lb)
                for it in items:
                    row = QWidget(); h = QHBoxLayout(row); h.setContentsMargins(0, 0, 0, 0); h.setSpacing(6)
                    b = QPushButton(f"{it['title'] or t('chat.untitled')}  ·  {stamp(it['updated'])}"); b.setObjectName("listrow")
                    b.setCheckable(True); b.setChecked(it["id"] == self.conv["id"]); b.setStyleSheet("text-align:left")
                    b.clicked.connect(lambda _=False, cid=it["id"]: (pop.close(), self.open_conv(cid)))
                    x = QPushButton("🗑"); x.setObjectName("small"); x.setToolTip(t("chat.delete")); x.setFixedWidth(int(40 * k))
                    x.clicked.connect(lambda _=False, it=it: remove(it))
                    h.addWidget(b, 1); h.addWidget(x); rows.addWidget(row)
                rows.addStretch()
            def remove(it):
                box = QMessageBox(pop); box.setStyleSheet(self.qss()); box.setWindowTitle(t("chat.delete"))
                box.setText(t("chat.delete_confirm", title=it["title"] or t("chat.untitled")))
                yes = box.addButton(t("settings.yes"), QMessageBox.YesRole)     # 按钮文字走语言文件，配色跟皮肤（2026-12-12 用户：黑框看不清）
                no = box.addButton(t("settings.no"), QMessageBox.NoRole); box.setDefaultButton(no)
                box.exec()
                if box.clickedButton() is not yes:
                    return
                if it["id"] == self.conv["id"]:              # 删的是正开着的这段：先换成一段新的空对话
                    self.conv = {**self.conv, "messages": []}
                    self.switch_to(new_conversation())
                delete_conv(folder, it["id"])
                pop.close(); QTimer.singleShot(0, self.show_list)   # 问话框会把弹出的列表关掉：删完重新打开，看到删后的列表
            fill()
            w = int(520 * k); h = min(int(560 * k), max(int(120 * k), int(46 * k) * max(1, len(list_convs(folder))) + 24))
            pop.resize(w, h)
            pop.move(self.list_btn.mapToGlobal(self.list_btn.rect().bottomLeft()))
            pop.show()
            self._list_pop = pop

        def open_conv(self, cid):
            if cid == self.conv["id"]:
                return
            c = load_conv(folder, cid)
            if c is not None:
                self.switch_to(c)

        def save(self):
            try:
                save_conv(folder, self.conv)
            except OSError:
                pass

        # ---- 附件 ----
        def set_image(self, path):
            self.image = path or ""
            pm = QPixmap(self.image) if self.image else QPixmap()
            if not pm.isNull():
                self.pic.setPixmap(pm.scaled(160, 90, Qt.KeepAspectRatio, Qt.SmoothTransformation))
            self.pic.setVisible(not pm.isNull()); self._attach_x()

        def set_files(self, paths):
            self.files = list(paths)
            self.files_lbl.setText("\n".join("📎 " + Path(f).name for f in self.files))
            self.files_lbl.setVisible(bool(self.files)); self._attach_x()

        def _attach_x(self):
            self.pic_x.setVisible(bool(self.image) or bool(self.files))

        def pick_files(self):
            from PySide6.QtWidgets import QFileDialog
            paths, _ = QFileDialog.getOpenFileNames(self, t("chat.attach"))
            self.attach(paths)

        def attach(self, paths):
            """图片：第一张直接给 AI 看；其他文件（表格、压缩包、skill……）把路径告诉 AI，让它自己去读。"""
            paths = [str(Path(p)) for p in paths if p]          # 统一成本机的路径写法（Windows 用反斜杠）
            imgs = [p for p in paths if Path(p).suffix.lower() in IMAGE_EXT]
            if imgs and not self.image:
                self.set_image(imgs[0]); paths = [p for p in paths if p != imgs[0]]
            self.set_files(self.files + [p for p in paths if p not in self.files])

        def take_mime(self, md):
            """拖进来的、Ctrl+V 粘贴的：文件或截图变成附件。处理了返回 True。"""
            local = [u.toLocalFile() for u in md.urls() if u.isLocalFile()] if md.hasUrls() else []
            if local:
                self.attach(local); return True
            if md.hasImage():
                img = md.imageData()
                if img is not None and not img.isNull():
                    paste_dir.mkdir(parents=True, exist_ok=True)
                    p = paste_dir / time.strftime("paste-%Y%m%d-%H%M%S.png")
                    img.save(str(p), "PNG"); self.attach([str(p)]); return True
            return False

        def dragEnterEvent(self, e):
            if e.mimeData().hasUrls() or e.mimeData().hasImage():
                e.acceptProposedAction()

        def dropEvent(self, e):
            if self.take_mime(e.mimeData()):
                e.acceptProposedAction()

        # ---- 消息 ----
        def add_widget(self, m):
            w = Message(m); self.list.insertWidget(self.list.count() - 1, w)
            if getattr(self, "follow", True):           # 用户往上翻着看旧的：新消息不把他拽下来
                QTimer.singleShot(0, lambda: self.area.verticalScrollBar().setValue(self.area.verticalScrollBar().maximum()))
            return w

        def explain_error(self, text):
            """ComfyUI 出错（用户 2026-12-12）：当前对话侧边栏勾了谁就找谁分析，回答不念；一个都没勾就让报错气泡出“让 AI 分析”按钮。"""
            tg = self.targets()
            if not tg:
                bus.publish("ui.explain_offer", text=text); return
            bus.publish("brain.ask", text=text, image="", targets=tg, turn_id=f"explain-{time.time():.3f}", speak=False,
                        mode="work", lead=self.lead())          # 报错分析：群聊时只让领头看

        def on_ask(self, text, image, targets=None, turn_id="", **_):   # 不管是谁问的（窗口、ComfyUI 报错解释），都记进来
            m = {"role": "user", "text": text, "time": time.time()}
            if image:
                m["image"] = image
            self.conv["messages"].append(m); self.add_widget(m)
            self.set_title(); self.set_busy(True)

        def _slot(self, agent_id, turn_id, label=""):
            """这家这一问的那一格；还没有就新开一格（群聊里各家各一格，谁先来谁在前）。"""
            key = (agent_id, turn_id)
            if key not in self.live:
                a = {"role": "agent", "text": "", "time": time.time(), "agent": label, "agent_id": agent_id, "turn_id": turn_id}
                self.conv["messages"].append(a); self.live[key] = self.add_widget(a)
                self.frames.setdefault(key, []).append(self.live[key])
                self.set_busy(True)
            return self.live[key]

        def on_speaking(self, agent_id, turn_id, on, text=""):
            """朗读到哪一段，哪一段就换底色、加粗边框；念完换回来。
            同一家同一问可能有好几格（群聊接着聊几轮）：按正在念的那句话找是哪一格（2026-12-12 修：以前只亮最新那格）。"""
            key = (agent_id, turn_id)
            if on:
                self.reading.add(key)
            else:
                self.reading.discard(key)
            self._stop_state()
            w = self._find_frame(key, text) if on else self.lit.pop(key, None)
            if on:
                old = self.lit.pop(key, None)
                if old is not None and old is not w:
                    self._light(old, False)
                if w is not None:
                    self.lit[key] = w
            if w is not None:
                self._light(w, bool(on))

        def _find_frame(self, key, text):
            """这家这一问的几格里，哪一格的内容里有正在念的这句话（比较时去掉空格标点）；找不到就用最新那格。"""
            norm = lambda s: re.sub(r"[\W_]+", "", (s or "").lower())
            alive = []
            for w in self.frames.get(key, []):
                try:
                    w.objectName()
                    if w.m in self.conv["messages"]:
                        alive.append(w)
                except RuntimeError:           # 那一格已经关掉了（换了对话、没话说被删）
                    pass
            self.frames[key] = alive
            probe = norm(text)[:12]
            if probe:
                for w in alive:
                    if probe in norm(w.m.get("text", "")):
                        return w
            return alive[-1] if alive else None

        def _light(self, w, on):
            try:
                w.setProperty("reading", on); w.style().unpolish(w); w.style().polish(w)
            except RuntimeError:
                pass

        def on_agent(self, label, agent_id="", turn_id="", **_):
            w = self._slot(agent_id, turn_id, label)
            if label:
                w.m["agent"] = label; w.refresh()

        def on_delta(self, text, agent_id="", turn_id="", **_):
            self._slot(agent_id, turn_id).append(text)
            if self.follow:                             # 用户没往上翻时，跟着滚到最新
                sb = self.area.verticalScrollBar()
                QTimer.singleShot(0, lambda: sb.setValue(sb.maximum()))

        def on_activity(self, kind, title, status, agent_id="", turn_id="", **_):
            c = self._slot(agent_id, turn_id)
            if kind == "thought":
                c.activity.setText(t("bubble.thinking"))
            else:
                key = {"completed": "bubble.tool_done", "failed": "bubble.tool_failed"}.get(status, "bubble.tool_running")
                c.activity.setText(t(key, title=title or "…"))
            c.activity.show()

        def on_permission(self, request_id, title, options, agent_id="", turn_id="", **_):
            c = self._slot(agent_id, turn_id)
            while c.perm_row.count():
                w = c.perm_row.takeAt(0).widget()
                if w is not None:
                    w.hide(); w.setParent(None); w.deleteLater()
            c.perm_q.setText(t("bubble.permission", title=title or "…"))
            def answer(oid):
                c.perm.hide(); bus.publish("ui.permission_answer", request_id=request_id, option_id=oid)
            for o in options:
                b = QPushButton(o.get("name") or o.get("id", ""))
                b.setObjectName("primary" if o.get("kind", "").startswith("allow") else "soft")
                b.clicked.connect(lambda _=False, oid=o.get("id", ""): answer(oid)); c.perm_row.addWidget(b)
            c.perm_row.addStretch(); c.perm.show()
            self.show_and_raise()

        def on_tools(self, tools, agent_id="", turn_id="", **_):
            """交接卡用（2026-12-15）：这一条回答里它读写了哪些文件、跑了什么，随对话存下（brain.reply 之前到）。"""
            c = self.live.get((agent_id, turn_id))
            if c is not None and tools:
                c.m["tools"] = list(tools)

        def on_reply(self, text, ok, login_cmd, agent_id="", turn_id="", **_):
            key = (agent_id, turn_id)
            if not text:                                  # 群聊里没话要说（[PASS]）：那一格去掉
                c = self.live.pop(key, None)
                if c is not None:
                    if c.m in self.conv["messages"]:
                        self.conv["messages"].remove(c.m)
                    c.hide(); c.setParent(None); c.deleteLater()
            else:
                c = self._slot(agent_id, turn_id); self.live.pop(key, None)
                c.m["text"] = text; c.m["time"] = time.time()
                if not ok:
                    c.m["error"] = True
                prob = "" if ok else problem_of(text)
                if self.problems.get(agent_id, "") != prob:
                    if prob:
                        self.problems[agent_id] = prob
                    else:
                        self.problems.pop(agent_id, None)
                    self.refresh_rail()
                c.streaming = False; c.activity.hide(); c.perm.hide(); c.refresh()
                self.conv["updated"] = time.time()
            self.set_busy(bool(self.live)); self.save()

        def set_busy(self, on):
            self.busy = on
            self._stop_state()

        def _stop_state(self):
            """停止按钮一直在；有 AI 在回、或者还在念，才能按（一按全停：回复、朗读、下一轮群聊）。"""
            self.stop_btn.setEnabled(bool(self.busy or self.reading))

        def send(self):                     # 回答中也能发：马上送进去，不排队，也不打断手上的活；要全停按“停止”（2026-12-15 用户定）
            text = self.input.toPlainText().strip()
            if not text and not self.image and not self.files:
                return
            if not text:                        # 只贴了图 / 只拖了文件、没打字：也发，替用户说一句“看看这个”
                text = t("chat.image_only") if self.image else t("chat.files_only")
            self.follow = True                  # 自己发了话：回到底部，跟着看回答
            tg = self.targets()
            if not tg:
                self.hint.setText(t("chat.pick_someone")); return
            if len(tg) > 1:
                mode = self.mode_from_words(text)
                if mode != self.mode():
                    self.set_mode(mode)
                if not self.lead() and not self.choose_lead():
                    self.hint.setText(t("chat.pick_lead")); return
            if self.files:
                text += "\n\n" + t("chat.attached", paths="\n".join(self.files))
            self.input.clear(); img = self.image; self.set_image(""); self.set_files([])
            bus.publish("avatar.set_state", state="working")
            bus.publish("brain.ask", text=text, image=img, targets=tg, turn_id=f"{time.time():.3f}", speak=True,
                        mode=self.mode(), lead=self.lead())

        # ---- 打开 ----
        def open(self, image="", text=""):
            if image:
                self.set_image(image)
            if text and not self.input.toPlainText().strip():
                self.input.setPlainText(text)
            self.show_and_raise(); self.input.setFocus()

        def show_and_raise(self):
            if self.isMinimized():
                self.showNormal()
            self.show(); self.raise_(); self.activateWindow()

        def showEvent(self, e):                 # 每次打开都按最新设置列出能用的 AI，并停在最新一条（接着聊）
            super().showEvent(e); self.refresh_rail(); bus.publish("ui.chat_visible", visible=True)
            self.to_bottom()

        def to_bottom(self):
            """滚到最新一条。窗口刚显示时长消息还在排版、高度会变，分几次滚，保证最后停在底部。"""
            self.follow = True
            sb = self.area.verticalScrollBar()
            for ms in (0, 80, 250, 600):
                QTimer.singleShot(ms, lambda: sb.setValue(sb.maximum()))

        def hideEvent(self, e):
            self._geom_timer.stop()
            super().hideEvent(e); bus.publish("ui.chat_visible", visible=False)

        def closeEvent(self, e):                # 关窗口只是藏起来，对话还在
            self.save_geom(); e.ignore(); self.hide()

        # ---- 语音输入 ----
        def toggle_mic(self):
            if recorder is None:
                return
            if not recorder.recording:
                try:
                    recorder.start()
                except Exception as ex:
                    self.hint.setText(t("ask.mic_failed", msg=str(ex)[:120])); return
                self.mic.setText("⏹"); self.hint.setText(t("ask.listening"))
            else:
                self.mic.setEnabled(False); self.hint.setText(t("ask.transcribing"))
                recorder.stop(self.sig.got.emit, self.sig.err.emit)

        def _heard(self, said):
            if said:
                self.input.insertPlainText(said)
            self.mic.setEnabled(True); self.mic.setText("🎤"); self.hint.setText(t("chat.hint"))
            self.input.setFocus()               # 识别的字留在输入框：有错字先改，再自己按回车 / 发送（用户 2026-12-11 定）

        def on_ptt(self, down):
            """按住说话的快捷键：按下开始录（顺手把对话窗口叫出来），松开就停、听字，字留在输入框里等用户核对后再发。"""
            if recorder is None:
                return
            if down:
                if not self.isVisible():
                    self.show()
                self.raise_()
                if not recorder.recording:
                    self.toggle_mic()
            elif recorder.recording:
                self.toggle_mic()

        def _heard_err(self, msg):
            self.mic.setEnabled(True); self.mic.setText("🎤"); self.hint.setText(t("ask.voice_error", msg=msg[:120]))

    win = ChatWindow()
    if win.ui.get("muted"):                 # 上次关掉时是静音：接着静音
        bus.publish("ui.mute", on=True)
    bus.subscribe("ui.open_chat", lambda image, text: win.open(image, text))
    bus.subscribe("brain.ask", win.on_ask)
    bus.subscribe("ui.explain_error", win.explain_error)
    bus.subscribe("brain.delta", win.on_delta)
    bus.subscribe("brain.agent", win.on_agent)
    bus.subscribe("brain.activity", win.on_activity)
    bus.subscribe("brain.permission", win.on_permission)
    bus.subscribe("brain.tools", win.on_tools)
    bus.subscribe("brain.reply", win.on_reply)
    bus.subscribe("speech.speaking", win.on_speaking)
    bus.subscribe("ui.ptt", win.on_ptt)
    bus.subscribe("brain.models", win.on_models)
    bus.subscribe("brain.memory", win.on_memory)
    bus.subscribe("ui.language_changed", win._retranslate)
    bus.subscribe("ui.theme_changed", win.restyle)
    bus.subscribe("agent.switched", lambda profile_id: win.refresh_rail())
    bus.subscribe("agents.changed", win.refresh_all)
    return win
