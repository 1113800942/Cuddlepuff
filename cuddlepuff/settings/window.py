"""新样式设置窗口：圆角卡片、左边分页（AI 小伙伴 / ComfyUI 陪跑 / 语音 / 外观与语言），配色跟预制风格走。
所有改动先改在一份副本上，点“保存”才写回；取消就什么都不变（预览过的风格也退回）。"""
import copy, json, threading, urllib.request
from pathlib import Path
from cuddlepuff import bus, i18n, theme
from cuddlepuff.i18n import t
from cuddlepuff.settings import profiles as P

ROOT = Path(__file__).resolve().parents[2]
MODE_KEY = {"cli": "profile.mode_cli", "api": "profile.mode_api"}
ICONS = {   # 线条小图标（24×24 的 SVG 路径）
    "agent": "M12 3a6 6 0 0 0-6 6c0 2.5 1.5 4 2.5 5v3h7v-3c1-1 2.5-2.5 2.5-5a6 6 0 0 0-6-6zM9.5 20h5",
    "comfy": "M5 6h5v5H5zM14 13h5v5h-5zM10 8.5h3a2 2 0 0 1 2 2V13",
    "voice": "M12 3a3 3 0 0 0-3 3v5a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM6 11a6 6 0 0 0 12 0M12 17v4",
    "look": "M12 3a9 9 0 1 0 0 18c1.5 0 2-1 2-2s-1-1.5-1-2.5 1-1.5 2-1.5h2a4 4 0 0 0 4-4c0-4.5-4-8-9-8z",
}


def _icon(d, color, size=20):
    from PySide6.QtCore import QByteArray, Qt
    from PySide6.QtGui import QIcon, QPixmap, QPainter
    from PySide6.QtSvg import QSvgRenderer
    svg = (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" fill="none" stroke="{color}" '
           f'stroke-width="2.2" stroke-linecap="round" stroke-linejoin="round"><path d="{d}"/></svg>')
    pm = QPixmap(size * 2, size * 2); pm.fill(Qt.transparent)
    p = QPainter(pm); QSvgRenderer(QByteArray(svg.encode())).render(p); p.end()
    return QIcon(pm)


def models_url(base):
    """http://127.0.0.1:8081 或 …/v1 都行：返回 …/v1/models。"""
    base = base.strip().rstrip("/")
    if base.endswith("/chat/completions"):
        base = base[: -len("/chat/completions")]
    if not base.rsplit("/", 1)[-1].startswith("v"):
        base += "/v1"
    return base + "/models"


def open_window(parent=None, voice_choices=None):   # i18n-fresh：每次打开都按当前语言和风格新建
    """voice_choices()：[(声音代号, 名字)]，由组装处给（设置不认识朗读模块）。"""
    from PySide6.QtCore import Qt, QObject, Signal, QSize, QEvent
    from PySide6.QtGui import QPixmap
    from PySide6.QtWidgets import (QDialog, QFrame, QGraphicsOpacityEffect, QVBoxLayout, QHBoxLayout, QGridLayout, QLabel, QPushButton,
                                   QButtonGroup, QStackedWidget, QScrollArea, QWidget, QLineEdit, QComboBox, QMenu, QApplication,
                                   QMessageBox, QSizeGrip)
    from cuddlepuff import settings as S
    Switch = theme.make_switch_class()
    s = S.load(); work = copy.deepcopy(s)
    orig_theme = theme.current()
    typed_keys = {}                     # 档案 id → 这次输入的新密钥
    old_remember = {p["id"]: p.get("remember_key", True) for p in s["profiles"]}
    state = {"sel": work["active_profile"]}

    dlg = QDialog(None, Qt.FramelessWindowHint | Qt.Dialog | Qt.WindowStaysOnTopHint)
    dlg.setAttribute(Qt.WA_TranslucentBackground)
    dlg.setMinimumSize(560, 420)

    def fit_to_text(grow_only=False):
        """窗口大小跟着文字大小走（字放大，窗口也放大），但不超出屏幕。grow_only：只放大不缩小（用户自己拉大过就不缩回去）。"""
        k = theme.scale()
        scr = (dlg.screen() or QApplication.primaryScreen()).availableGeometry()
        w = min(int(900 * k), int(scr.width() * 0.95)); h = min(int(650 * k), int(scr.height() * 0.92))
        if grow_only:
            w, h = max(w, dlg.width()), max(h, dlg.height())
        dlg.resize(w, h)
        g = dlg.frameGeometry()                                  # 放大后别跑出屏幕
        dlg.move(max(scr.left(), min(g.left(), scr.right() - w)), max(scr.top(), min(g.top(), scr.bottom() - h)))
    saved_geom = S.window_geom()                 # 上次的位置宽窄（2026-12-12 用户定）；没有就按字号定大小、放屏幕正中
    if saved_geom:
        theme.place_window(dlg, saved_geom, (dlg.width(), dlg.height()))
    else:
        fit_to_text(); theme.place_window(dlg, None, (dlg.width(), dlg.height()))
    outer = QVBoxLayout(dlg); outer.setContentsMargins(8, 8, 8, 8)

    class EdgeResize(QObject):
        """没有系统边框的窗口：鼠标放在外圈 8 像素上显示拉伸箭头，按住拖就能改大小（交给系统做，和普通窗口一样）。"""
        M = 10
        def edges(self, p):
            e = Qt.Edges()
            if p.x() <= self.M: e |= Qt.LeftEdge
            if p.x() >= dlg.width() - self.M: e |= Qt.RightEdge
            if p.y() <= self.M: e |= Qt.TopEdge
            if p.y() >= dlg.height() - self.M: e |= Qt.BottomEdge
            return e
        def eventFilter(self, obj, ev):
            t_ = ev.type()
            if t_ not in (QEvent.MouseMove, QEvent.MouseButtonPress):
                return False
            p = ev.position().toPoint() if obj is dlg else obj.mapTo(dlg, ev.position().toPoint())
            if t_ == QEvent.MouseMove and not ev.buttons():
                e = self.edges(p)
                cur = (Qt.SizeFDiagCursor if e in (Qt.LeftEdge | Qt.TopEdge, Qt.RightEdge | Qt.BottomEdge) else
                       Qt.SizeBDiagCursor if e in (Qt.RightEdge | Qt.TopEdge, Qt.LeftEdge | Qt.BottomEdge) else
                       Qt.SizeHorCursor if e in (Qt.LeftEdge, Qt.RightEdge) else
                       Qt.SizeVerCursor if e in (Qt.TopEdge, Qt.BottomEdge) else None)
                dlg.setCursor(cur) if cur is not None else dlg.unsetCursor()
            elif t_ == QEvent.MouseButtonPress and ev.button() == Qt.LeftButton:
                e = self.edges(p)
                if e and dlg.windowHandle() is not None:
                    dlg.windowHandle().startSystemResize(e); return True
            return False
    dlg.setMouseTracking(True)
    edge = EdgeResize(dlg); dlg.installEventFilter(edge)
    win = QFrame(); win.setObjectName("win"); outer.addWidget(win)
    win.setMouseTracking(True); win.installEventFilter(edge)        # 窗口外圈透明的地方点不到时，贴边那一圈也能拉
    root = QVBoxLayout(win); root.setContentsMargins(0, 0, 0, 0); root.setSpacing(0)

    # ---- 标题栏（按住拖动窗口）----
    class TitleBar(QFrame):
        def mousePressEvent(self, e):
            self._d = e.globalPosition().toPoint() - dlg.frameGeometry().topLeft()
        def mouseMoveEvent(self, e):
            if getattr(self, "_d", None) is not None:
                dlg.move(e.globalPosition().toPoint() - self._d)
        def mouseReleaseEvent(self, e):
            self._d = None
    bar = TitleBar(); bar.setObjectName("titlebar"); root.addWidget(bar)
    hb = QHBoxLayout(bar); hb.setContentsMargins(18, 12, 14, 12); hb.setSpacing(12)
    av = QLabel(); av.setObjectName("avatar"); av.setFixedSize(40, 40); av.setAlignment(Qt.AlignCenter)
    icon_file = ROOT / "characters" / work.get("character", "c_niang") / "icon.png"
    if icon_file.exists():
        av.setPixmap(QPixmap(str(icon_file)).scaled(34, 34, Qt.KeepAspectRatio, Qt.SmoothTransformation))
    hb.addWidget(av)
    tcol = QVBoxLayout(); tcol.setSpacing(0)
    tl = QLabel(t("settings.title")); tl.setObjectName("title"); tcol.addWidget(tl)
    sub = QLabel(t("settings.subtitle")); sub.setObjectName("muted"); tcol.addWidget(sub)
    hb.addLayout(tcol); hb.addStretch()
    close = QPushButton("×"); close.setObjectName("close"); close.setToolTip(t("settings.cancel")); close.clicked.connect(dlg.reject)
    hb.addWidget(close)

    body = QHBoxLayout(); body.setContentsMargins(0, 0, 0, 0); body.setSpacing(0); root.addLayout(body, 1)
    grip = QSizeGrip(win); grip.setFixedSize(18, 18); grip.setToolTip("")          # 右下角拖动改大小
    def place_grip(*_):
        grip.move(win.width() - grip.width() - 4, win.height() - grip.height() - 4); grip.raise_()
    _wr = win.resizeEvent
    win.resizeEvent = lambda e: (_wr(e), place_grip())
    side = QFrame(); side.setObjectName("side"); side.setFixedWidth(int(196 * theme.scale())); body.addWidget(side)   # 左栏宽度跟着字号
    sv = QVBoxLayout(side); sv.setContentsMargins(14, 18, 14, 18); sv.setSpacing(8)
    stack = QStackedWidget(); right = QVBoxLayout(); right.setContentsMargins(22, 18, 22, 18); right.setSpacing(12)
    right.addWidget(stack, 1); body.addLayout(right, 1)
    tabs = QButtonGroup(dlg); tab_btns = []

    def page(title, subtitle):
        area = QScrollArea(); area.setWidgetResizable(True); area.setFrameShape(QFrame.NoFrame)
        inner = QWidget(); v = QVBoxLayout(inner); v.setContentsMargins(0, 0, 8, 0); v.setSpacing(14)
        head = QHBoxLayout(); h = QLabel(title); h.setObjectName("h1"); head.addWidget(h)
        m = QLabel(subtitle); m.setObjectName("muted"); m.setWordWrap(True)      # 长语言（俄、德）自动换行，不把页面撑宽
        head.addWidget(m, 1); v.addLayout(head)
        area.setWidget(inner); stack.addWidget(area)
        return v

    def card():
        f = QFrame(); f.setObjectName("card"); lay = QVBoxLayout(f); lay.setContentsMargins(18, 16, 18, 16); lay.setSpacing(10)
        return f, lay

    def field(label, widget):
        box = QVBoxLayout(); box.setSpacing(4)
        lab = QLabel(label); lab.setObjectName("muted"); box.addWidget(lab); box.addWidget(widget)
        return box

    for key, ico in (("settings.tab_agent", "agent"), ("settings.tab_comfy", "comfy"),
                     ("settings.tab_voice", "voice"), ("settings.tab_look", "look")):
        b = QPushButton(t(key)); b.setObjectName("tab"); b.setCheckable(True); b.setIconSize(QSize(20, 20))
        b._ico = ico; tabs.addButton(b, len(tab_btns)); sv.addWidget(b); tab_btns.append(b)
    sv.addStretch()
    legal_btn = QPushButton(t("legal.link")); legal_btn.setObjectName("link")      # 免责声明：点开是第一次打开时那份协议（2026-12-15 用户）
    legal_btn.clicked.connect(lambda: bus.publish("ui.open_legal")); sv.addWidget(legal_btn)
    note = QFrame(); note.setObjectName("note"); nl = QVBoxLayout(note); nl.setContentsMargins(12, 10, 12, 10)
    nt = QLabel(t("settings.shell_note")); nt.setObjectName("muted"); nt.setWordWrap(True); nl.addWidget(nt); sv.addWidget(note)
    tabs.idClicked.connect(stack.setCurrentIndex)

    # ================= AI 小伙伴 =================
    v = page(t("settings.tab_agent"), t("settings.agent_sub"))
    grid_host = QWidget(); grid = QGridLayout(grid_host); grid.setContentsMargins(0, 0, 0, 0); grid.setSpacing(12)
    v.addWidget(grid_host)
    for col in range(4):
        grid.setColumnStretch(col, 1)          # 一排固定 4 格，档案少时卡片也不拉宽
    add = QPushButton(t("settings.add_profile")); add.setObjectName("dashed"); v.addWidget(add)
    detail, dl = card(); v.addWidget(detail)
    cont = Switch(t("settings.continue")); cont.setChecked(bool(work["brain"].get("continue_session", True)))
    cont.toggled.connect(lambda on: work["brain"].__setitem__("continue_session", on))
    v.addWidget(cont)
    clear = QPushButton(t("settings.clear_keys")); clear.setObjectName("link"); v.addWidget(clear, 0, Qt.AlignLeft)
    v.addStretch()
    card_group = QButtonGroup(dlg); card_group.setExclusive(True)

    def prof(pid=None):
        pid = pid or state["sel"]
        return next((p for p in work["profiles"] if p["id"] == pid), work["profiles"][0])

    def where(p):
        if p.get("mode") == "cli":
            return (p.get("cli_command") or "").replace("{prompt}", "").strip().strip('"').split("\\")[-1]
        return (p.get("base_url") or "").replace("https://", "").replace("http://", "")

    def render_cards():
        for b in card_group.buttons():
            card_group.removeButton(b); b.hide(); b.setParent(None); b.deleteLater()
        c = theme.colors()
        for i, p in enumerate(work["profiles"]):
            b = QPushButton(); b.setObjectName("pcard"); b.setCheckable(True); b.setMinimumHeight(int(112 * theme.scale()))   # 卡片高度跟着字号
            lay = QVBoxLayout(b); lay.setContentsMargins(12, 10, 12, 10); lay.setSpacing(4)
            top = QHBoxLayout()
            blob = QLabel((p.get("name") or "?")[:1].upper()); blob.setFixedSize(32, 32); blob.setAlignment(Qt.AlignCenter)
            blob.setStyleSheet(f"background:{c['blobs'][i % 4]};border-radius:11px;font-weight:800;font-size:15px")
            pm = theme.round_pixmap(S.avatar_path(p), 32)        # 选了头像就显示头像
            if pm is not None:
                blob.setPixmap(pm); blob.setStyleSheet("background:transparent")
            top.addWidget(blob); top.addStretch()
            if len(work["profiles"]) > 1:              # 角上的删除键（至少留一张）
                x = QPushButton("×"); x.setObjectName("cardx"); x.setFixedSize(24, 24); x.setToolTip(t("settings.delete_profile"))
                x.clicked.connect(lambda _=False, pid=p["id"]: remove_profile(pid)); top.addWidget(x)
            lay.addLayout(top)
            nm = QLabel(); nm.setObjectName("h2"); lay.addWidget(nm)
            nm.setText(nm.fontMetrics().elidedText(p.get("name") or "?", Qt.ElideRight, 150)); nm.setToolTip(p.get("name") or "")
            ch = QLabel(t(MODE_KEY[p.get("mode", "cli")])); ch.setObjectName("chip"); lay.addWidget(ch, 0, Qt.AlignLeft)
            wh = QLabel(where(p)); wh.setObjectName("muted"); lay.addWidget(wh)
            why = P.why_unusable(p)                    # 用不了：卡片变灰，写上原因（点开照常能改）
            if why == "settings.card_no_key" and typed_keys.get(p["id"]):
                why = ""                               # 这次刚输入了密钥（还没按保存）：不算没密钥
            b.setProperty("off", bool(why))
            parts = [blob, nm, ch, wh]
            if why:
                for w in (blob, nm, ch, wh):
                    fx = QGraphicsOpacityEffect(w); fx.setOpacity(0.45); w.setGraphicsEffect(fx)
                off = QLabel(t(why)); off.setObjectName("cardoff"); off.setWordWrap(True); lay.addWidget(off); parts.append(off)
            for w in parts:
                w.setAttribute(Qt.WA_TransparentForMouseEvents)
            b.setChecked(p["id"] == state["sel"])
            b.clicked.connect(lambda _=False, pid=p["id"]: pick(pid))
            card_group.addButton(b); grid.addWidget(b, i // 4, i % 4)
        have = {p.get("provider") for p in work["profiles"]}
        ghosts = [pid for pid in P.FEATURED if pid not in have and pid not in work.get("hidden_featured", [])]
        for j, pid in enumerate(ghosts):                # 主流几家还没建：虚线卡片，点一下就建好
            i = len(work["profiles"]) + j
            b = QPushButton(); b.setObjectName("pghost"); b.setMinimumHeight(int(112 * theme.scale()))
            lay = QVBoxLayout(b); lay.setContentsMargins(12, 10, 12, 10); lay.setSpacing(4)
            blob = QLabel(P.provider_name(pid)[:1].upper()); blob.setFixedSize(32, 32); blob.setAlignment(Qt.AlignCenter)
            blob.setStyleSheet(f"background:{c['chip']};color:{c['muted']};border-radius:11px;font-weight:800;font-size:15px")
            gtop = QHBoxLayout(); gtop.addWidget(blob); gtop.addStretch()
            x = QPushButton("×"); x.setObjectName("cardx"); x.setFixedSize(24, 24); x.setToolTip(t("settings.hide_card"))
            x.clicked.connect(lambda _=False, pid=pid: hide_featured(pid)); gtop.addWidget(x)
            lay.addLayout(gtop)
            nm = QLabel(P.provider_name(pid)); nm.setObjectName("h2"); nm.setStyleSheet(f"color:{c['muted']}"); lay.addWidget(nm)
            ch = QLabel(t("settings.not_set")); ch.setObjectName("chip"); lay.addWidget(ch, 0, Qt.AlignLeft)
            wh = QLabel(t("settings.tap_to_add")); wh.setObjectName("muted"); lay.addWidget(wh)
            for x in (blob, nm, ch, wh):
                x.setAttribute(Qt.WA_TransparentForMouseEvents)
            b.clicked.connect(lambda _=False, pid=pid: _new(pid))
            card_group.addButton(b); grid.addWidget(b, i // 4, i % 4)

    def hide_featured(pid):                    # “未设置”卡片点 ×：不再摆出来（还能从“＋ 新建连接档案”加回来）
        work.setdefault("hidden_featured", [])
        if pid not in work["hidden_featured"]:
            work["hidden_featured"].append(pid)
        render_cards()

    def remove_profile(pid):                   # 删掉一张卡片（保存后生效，取消就还原）；至少留一张
        if len(work["profiles"]) <= 1:
            return
        gone = next(x for x in work["profiles"] if x["id"] == pid)
        work["profiles"] = [x for x in work["profiles"] if x["id"] != pid]
        prov = gone.get("provider")
        if prov in P.FEATURED and all(x.get("provider") != prov for x in work["profiles"]):
            hide_featured(prov)                # 主流那几家删了就是不用了，别再冒出“未设置”卡片
        if work["active_profile"] == pid:
            work["active_profile"] = work["profiles"][0]["id"]
        if state["sel"] == pid:
            state["sel"] = work["active_profile"]
        render_cards(); render_detail()

    def pick(pid):                             # 点卡片＝选它来用（保存后生效），同时下面显示它的详情
        state["sel"] = pid; work["active_profile"] = pid
        render_cards(); render_detail()

    def clear_layout(lay):
        while lay.count():
            it = lay.takeAt(0)
            w = it.widget()                    # 先拿住：setParent 之后 it.widget() 会变成空
            if w is not None:
                w.hide(); w.setParent(None); w.deleteLater()
            elif it.layout():
                clear_layout(it.layout())

    class Sig(QObject):
        models = Signal(list, str)
    sig = Sig(dlg)

    def render_detail():
        clear_layout(dl); p = prof()
        row = QHBoxLayout()
        nm = QLineEdit(p.get("name", "")); nm.textChanged.connect(lambda x: (p.__setitem__("name", x), render_cards()))
        row.addLayout(field(t("settings.p_name"), nm), 1)
        # 哪一家＝这张卡本身，不能改（以前是下拉框，滚轮划过就会悄悄换成别家）
        prov = QLineEdit(P.provider_name(p.get("provider", "custom"))); prov.setReadOnly(True)
        row.addLayout(field(t("settings.p_provider"), prov), 1)
        av = QPushButton(); av.setObjectName("small"); av.setFixedSize(56, 56)     # 头像：点一下换
        def show_av():
            pm = theme.round_pixmap(S.avatar_path(p), 40)
            av.setIcon(pm if pm is not None else QPixmap()); av.setIconSize(QSize(40, 40))
            av.setText("" if pm is not None else (p.get("name") or "?")[:1].upper())
        def pick_av():
            m = QMenu(dlg); m.setStyleSheet(theme.window_qss())
            def put(choice):
                if choice.startswith("file:"):
                    stored = S.store_avatar_file(p["id"], choice[5:])
                    if not stored:
                        return
                    choice = "file:" + stored
                p["avatar"] = choice; show_av(); render_cards()
            m.addAction(t("avatar.letter"), lambda: put(""))
            for name, icon in S.characters():
                ic = theme.round_pixmap(icon, 24)
                a_ = m.addAction(t(f"char.{name}"), lambda n=name: put("char:" + n))
                if ic is not None:
                    a_.setIcon(ic)
            def from_file():
                from PySide6.QtWidgets import QFileDialog
                f, _ = QFileDialog.getOpenFileName(dlg, t("avatar.pick"), "", "Images (*.png *.jpg *.jpeg *.webp *.bmp *.gif)")
                if f:
                    put("file:" + f)
            m.addAction(t("avatar.pick"), from_file)
            m.exec(av.mapToGlobal(av.rect().bottomLeft()))
        av.clicked.connect(pick_av); show_av()
        row.addLayout(field(t("settings.p_avatar"), av))
        if voice_choices is not None:                # 这一家的声音：选了先念一句试听，保存时一起存
            vb = QPushButton(); vb.setObjectName("small")
            def show_vb():
                names = dict(voice_choices())
                vb.setText(names.get(p.get("voice", ""), names.get("", "")) or t("voice.default"))
            def pick_voice():
                m = QMenu(dlg); m.setStyleSheet(theme.window_qss())
                for code, name in voice_choices():
                    a_ = m.addAction(name, lambda c=code: (p.__setitem__("voice", c), show_vb(),
                                                         bus.publish("speech.preview", voice=c)))
                    a_.setCheckable(True); a_.setChecked(code == p.get("voice", ""))
                m.addSeparator()             # 克隆好了再点这个按钮，新声音就在菜单里
                m.addAction(t("voice.clone_new"), lambda: bus.publish("ui.clone_voice", agent_id=""))
                m.exec(vb.mapToGlobal(vb.rect().bottomLeft()))
            vb.clicked.connect(pick_voice); show_vb()
            row.addLayout(field(t("voice.menu"), vb))
        dl.addLayout(row)
        # ---- 滑杆：本机命令行 | API ----
        seg = QHBoxLayout(); seg.setSpacing(0); grp = QButtonGroup(dl)
        for mode in ("cli", "api"):
            b = QPushButton(t(MODE_KEY[mode])); b.setObjectName("seg_l" if mode == "cli" else "seg_r"); b.setCheckable(True)
            b.setChecked(p.get("mode", "cli") == mode); b.setEnabled(mode == "api" or P.has_cli(p))
            b.clicked.connect(lambda _=False, m=mode: (p.__setitem__("mode", m), render_cards(), render_detail()))
            grp.addButton(b); seg.addWidget(b)
        seg.addStretch(); dl.addLayout(seg)
        if not P.has_cli(p):
            p["mode"] = "api"
            only = QLabel(t("settings.api_only")); only.setObjectName("muted"); dl.addWidget(only)
        if p.get("mode", "cli") == "cli":
            cmd = QLineEdit(p.get("cli_command", "")); cflag = QLineEdit(p.get("cli_continue", ""))
            ccmd = QLineEdit(p.get("cli_continue_command", "")); ccmd.setPlaceholderText(t("settings.p_cont_cmd_hint"))
            cmd.textChanged.connect(lambda x: p.__setitem__("cli_command", x))
            cflag.textChanged.connect(lambda x: p.__setitem__("cli_continue", x))
            ccmd.textChanged.connect(lambda x: p.__setitem__("cli_continue_command", x))
            dl.addLayout(field(t("settings.cli_command"), cmd))
            r2 = QHBoxLayout(); r2.addLayout(field(t("settings.cli_continue"), cflag), 1)
            r2.addLayout(field(t("settings.p_cont_cmd"), ccmd), 2); dl.addLayout(r2)
            hint = QLabel(t("settings.cli_hint")); hint.setObjectName("muted"); hint.setWordWrap(True); dl.addWidget(hint)
            if P.can_acp(p):                         # 这家能走新连接方式（ACP）
                acp = Switch(t("settings.use_acp")); acp.setChecked(bool(p.get("use_acp", True)))
                acp.toggled.connect(lambda on: p.__setitem__("use_acp", on)); dl.addWidget(acp)
        else:
            reg = P.region_of(p)
            if reg:                                   # 有国际版和国内版：再一个滑杆
                rrow = QHBoxLayout(); rrow.setSpacing(0); rgrp = QButtonGroup(dl)
                for i, r in enumerate(P.REGIONS[p["provider"]]):
                    b = QPushButton(t(f"settings.region_{r}")); b.setObjectName("seg_l" if i == 0 else "seg_r")
                    b.setCheckable(True); b.setChecked(r == reg)
                    b.clicked.connect(lambda _=False, r=r: (P.set_region(p, r), render_cards(), render_detail()))
                    rgrp.addButton(b); rrow.addWidget(b)
                rrow.addStretch(); dl.addLayout(rrow)
            url = QLineEdit(p.get("base_url", "")); url.textChanged.connect(lambda x: p.__setitem__("base_url", x))
            dl.addLayout(field(t("settings.url"), url))
            if P.can_acp(p):                         # API 一边也能走 ACP（如 Claude，用官方连接小程序）
                acp = Switch(t("settings.use_acp")); acp.setChecked(bool(p.get("use_acp", True)))
                acp.toggled.connect(lambda on: p.__setitem__("use_acp", on)); dl.addWidget(acp)
                if P.acp_api_entry(p.get("provider")) is None:
                    miss = QLabel(t("settings.acp_missing")); miss.setObjectName("muted"); miss.setWordWrap(True); dl.addWidget(miss)
            if P.needs_project(p):                    # Yandex：目录 ID
                prj = QLineEdit(p.get("project", "")); prj.textChanged.connect(lambda x: p.__setitem__("project", x.strip()))
                dl.addLayout(field(t("settings.project_id"), prj))
            model = QComboBox(); model.setEditable(True); model.setEditText(p.get("model", ""))
            model.editTextChanged.connect(lambda x: p.__setitem__("model", x))
            r2 = QHBoxLayout(); r2.addLayout(field(t("settings.model"), model), 2)
            test = QPushButton(t("settings.test")); test.setObjectName("small"); r2.addWidget(test, 0, Qt.AlignBottom)
            dl.addLayout(r2)
            status = QLabel(""); status.setObjectName("muted"); status.setWordWrap(True); dl.addWidget(status)
            def run_test():
                status.setText(t("settings.testing")); key = typed_keys.get(p["id"]) or P.get_key(p)
                def work_():
                    try:
                        req = urllib.request.Request(models_url(p.get("base_url", "")),
                                                     headers=({"Authorization": "Bearer " + key} if key else {})
                                                     | ({"OpenAI-Project": p["project"]} if P.needs_project(p) and p.get("project") else {}))
                        with urllib.request.urlopen(req, timeout=8) as r:
                            data = json.loads(r.read())
                        ids = [m.get("id", "") for m in data.get("data", []) if m.get("id")]
                        sig.models.emit(ids, "")
                    except Exception as e:
                        sig.models.emit([], str(e)[:160])
                threading.Thread(target=work_, daemon=True).start()
            def got(ids, err):
                if err:
                    status.setText(t("settings.test_fail", err=err)); return
                cur = model.currentText(); model.clear(); model.addItems(ids); model.setEditText(cur or (ids[0] if ids else ""))
                status.setText(t("settings.test_ok", n=len(ids)))
            if state.get("got") is not None:      # 换了档案：先断开上一张详情的接收函数
                sig.models.disconnect(state["got"])
            state["got"] = got; sig.models.connect(got); test.clicked.connect(run_test)
            key = QLineEdit(); key.setEchoMode(QLineEdit.Password)
            key.setPlaceholderText(t("settings.p_key_saved") if P.get_key(p) else t("settings.api_key"))
            key.textChanged.connect(lambda x: typed_keys.__setitem__(p["id"], x))
            r3 = QHBoxLayout(); r3.addLayout(field(t("settings.api_key"), key), 2)
            rem = Switch(t("settings.remember_key")); rem.setChecked(bool(p.get("remember_key", True)))
            rem.toggled.connect(lambda on: p.__setitem__("remember_key", on))
            r3.addWidget(rem, 1, Qt.AlignBottom); dl.addLayout(r3)
            rh = QLabel(t("settings.remember_hint")); rh.setObjectName("muted"); rh.setWordWrap(True); dl.addWidget(rh)
        acts = QHBoxLayout()
        acts.addStretch()
        if len(work["profiles"]) > 1:
            rm = QPushButton(t("settings.delete_profile")); rm.setObjectName("link")
            rm.clicked.connect(lambda _=False, pid=p["id"]: remove_profile(pid)); acts.addWidget(rm)
        dl.addLayout(acts)

    def add_profile():
        m = QMenu(dlg); m.setStyleSheet(theme.window_qss())     # 弹出菜单是单独的窗口，要单独套上主题
        for pid in P.ORDER:
            m.addAction(P.provider_name(pid), lambda pid=pid: _new(pid))
        m.exec(add.mapToGlobal(add.rect().bottomLeft()))
    def _new(pid):
        if pid in work.get("hidden_featured", []):
            work["hidden_featured"].remove(pid)
        same = next((x for x in work["profiles"] if x.get("provider") == pid), None)
        if same is not None and pid not in ("custom", "local"):   # 每家一张卡：已经有了就选中它，不再建第二张
            pick(same["id"]); return
        p = P.new_profile(pid); work["profiles"].append(p)
        pick(p["id"])
    add.clicked.connect(add_profile)

    def clear_keys():
        box = QMessageBox(dlg); box.setStyleSheet(theme.window_qss()); box.setWindowTitle(t("settings.clear_keys")); box.setText(t("settings.clear_keys_confirm"))
        yes = box.addButton(t("settings.yes"), QMessageBox.YesRole); box.addButton(t("settings.no"), QMessageBox.NoRole)
        box.exec()
        if box.clickedButton() is yes:
            P.clear_all_keys(work["profiles"] + s["profiles"]); typed_keys.clear(); render_detail()
    clear.clicked.connect(clear_keys)
    render_cards(); render_detail()

    # ================= ComfyUI 陪跑 =================
    v = page(t("settings.tab_comfy"), t("settings.comfy_sub")); cf = work["comfy"]
    f, lay = card(); v.addWidget(f)
    c_on = Switch(t("settings.comfy_on")); c_on.setChecked(bool(cf["enabled"])); lay.addWidget(c_on)
    c_url = QLineEdit(cf["url"]); lay.addLayout(field(t("settings.comfy_url"), c_url))
    c_say = Switch(t("settings.comfy_say")); c_say.setChecked(bool(cf["speak_done"])); lay.addWidget(c_say)
    c_txt = QLineEdit(cf["done_text"]); c_txt.setPlaceholderText(t("comfy.done_text")); lay.addLayout(field(t("settings.comfy_text"), c_txt))
    c_exp = Switch(t("settings.comfy_explain")); c_exp.setChecked(bool(cf["explain_errors"])); lay.addWidget(c_exp)
    v.addStretch()

    # ================= 语音 =================
    v = page(t("settings.tab_voice"), t("settings.voice_header")); vo = work["voice"]
    f, lay = card(); v.addWidget(f)
    lang = QComboBox(); lang.addItem(t("settings.voice_auto"), "auto")
    for code in ("zh", "en", "ja", "ko", "es", "fr", "de", "ru", "pt"):
        lang.addItem(i18n.LANG_NAMES[code], code)
    i = lang.findData(vo["language"]); lang.setCurrentIndex(i if i >= 0 else 0); lang.setEditable(True)
    lay.addLayout(field(t("settings.voice_lang"), lang))
    size = QComboBox()
    for label_key, code in [("tiny", "tiny"), ("base", "base"), ("small", "small"), ("medium", "medium"), ("large", "large-v3")]:
        size.addItem(t(f"settings.size_{label_key}"), code)
    i = size.findData(vo["model"]); size.setCurrentIndex(i if i >= 0 else 2)
    lay.addLayout(field(t("settings.voice_size"), size))
    from PySide6.QtGui import QKeySequence
    from PySide6.QtWidgets import QKeySequenceEdit
    ptt = QKeySequenceEdit(QKeySequence(vo.get("ptt_hotkey") or S.DEFAULTS["voice"]["ptt_hotkey"]))
    ptt.setMaximumSequenceLength(1) if hasattr(ptt, "setMaximumSequenceLength") else None
    lay.addLayout(field(t("settings.ptt_hotkey"), ptt))
    ph = QLabel(t("settings.ptt_hint")); ph.setObjectName("muted"); ph.setWordWrap(True); lay.addWidget(ph)
    v.addStretch()

    # ================= 外观与语言 =================
    v = page(t("settings.tab_look"), t("settings.look_sub"))
    f, lay = card(); v.addWidget(f)
    tlab = QLabel(t("settings.theme")); tlab.setObjectName("h2"); lay.addWidget(tlab)
    trow = QHBoxLayout(); trow.setSpacing(12); lay.addLayout(trow)
    theme_group = QButtonGroup(dlg)
    for name in theme.ORDER:
        tc = theme.THEMES[name]
        b = QPushButton(); b.setObjectName("theme"); b.setCheckable(True); b.setMinimumSize(int(170 * theme.scale()), int(120 * theme.scale()))
        bl = QVBoxLayout(b); bl.setContentsMargins(10, 10, 10, 10); bl.setSpacing(6)
        sw = QLabel(); sw.setFixedHeight(64)
        sw.setStyleSheet(f"background:qlineargradient(x1:0,y1:0,x2:1,y2:0,stop:0 {tc['bg']},stop:0.33 {tc['bg']},"
                         f"stop:0.34 {tc['accent_soft']},stop:0.66 {tc['accent_soft']},stop:0.67 {tc['accent']},stop:1 {tc['accent']});"
                         f"border:2px solid {tc['line']};border-radius:12px")
        nl_ = QLabel(t(f"theme.{name}")); nl_.setObjectName("h2"); nl_.setAlignment(Qt.AlignCenter)
        for w in (sw, nl_):
            w.setAttribute(Qt.WA_TransparentForMouseEvents)
        bl.addWidget(sw); bl.addWidget(nl_)
        b.setChecked(name == theme.current())
        b.clicked.connect(lambda _=False, n=name: preview(n))
        theme_group.addButton(b); trow.addWidget(b)
    f, lay = card(); v.addWidget(f)
    ui = QComboBox(); ui.setObjectName("ui_language"); ui.addItem(t("settings.ui_language_auto"), "auto")
    for code in i18n.available():
        ui.addItem(i18n.LANG_NAMES.get(code, code), code)
    i = ui.findData(work.get("ui_language", "auto")); ui.setCurrentIndex(i if i >= 0 else 0)
    lay.addLayout(field(t("settings.ui_language"), ui))
    # 文字大小：全部窗口一起变（对话窗口、设置、气泡），当场生效
    zbox = QWidget(); zrow = QHBoxLayout(zbox); zrow.setContentsMargins(0, 0, 0, 0)
    zl = QLabel(); zl.setObjectName("h2")
    def show_z():
        zl.setText(f"{round(theme.scale() * 100)}%")
    def bump(step):
        z = round(min(theme.SCALE_MAX, max(theme.SCALE_MIN, theme.scale() + 0.1 * step)), 1)
        bus.publish("ui.text_scale", scale=z); restyle(); show_z()
        side.setFixedWidth(int(196 * theme.scale())); fit_to_text(grow_only=step > 0)
    zs = QPushButton(t("chat.font_smaller")); zs.setObjectName("small"); zs.clicked.connect(lambda: bump(-1))
    zb = QPushButton(t("chat.font_bigger")); zb.setObjectName("small"); zb.clicked.connect(lambda: bump(1))
    zrow.addWidget(zs); zrow.addWidget(zl); zrow.addWidget(zb); zrow.addStretch(); show_z()
    lay.addLayout(field(t("settings.text_size"), zbox))
    v.addStretch()

    def restyle():
        dlg.setStyleSheet(theme.window_qss())
        c = theme.colors()
        for b in tab_btns:
            b.setIcon(_icon(ICONS[b._ico], c["text"]))
        render_cards()
        for w in dlg.findChildren(Switch):
            w.update()

    def preview(name):
        theme.set_theme(name); restyle()

    # ---- 底部按钮 ----
    foot = QHBoxLayout(); foot.addStretch()
    cancel = QPushButton(t("settings.cancel")); cancel.setObjectName("soft"); cancel.clicked.connect(dlg.reject)
    save = QPushButton(t("settings.save")); save.setObjectName("primary"); save.clicked.connect(dlg.accept)
    foot.addWidget(cancel); foot.addWidget(save); right.addLayout(foot)

    tab_btns[0].setChecked(True); restyle()
    if parent is not None:
        g = parent.frameGeometry(); dlg.move(max(0, g.left() - dlg.width() - 20), max(0, g.top() - 200))

    class NoWheelOnCombo(QObject):       # 滚轮划过下拉框时不改选项，而是滚动页面（防止无意中改掉设置）
        def eventFilter(self, obj, ev):
            from PySide6.QtCore import QEvent
            if ev.type() == QEvent.Wheel and isinstance(obj, QComboBox) and not obj.view().isVisible():
                w = obj.parentWidget()
                while w is not None and not isinstance(w, QScrollArea):
                    w = w.parentWidget()
                if w is not None:
                    sb = w.verticalScrollBar(); sb.setValue(sb.value() - ev.angleDelta().y() // 2)
                return True
            return False
    guard = NoWheelOnCombo(dlg); QApplication.instance().installEventFilter(guard)
    try:
        ok = dlg.exec()
    finally:
        QApplication.instance().removeEventFilter(guard)
        S.save_window_geom(theme.window_rect(dlg))   # 保存、取消、点 × 都记住这次的位置宽窄
    if not ok:
        theme.set_theme(orig_theme)
        return False
    # ---- 保存 ----
    code = lang.currentData() if lang.currentText() == lang.itemText(lang.currentIndex()) else lang.currentText().strip()
    work["comfy"].update(enabled=c_on.isChecked(), url=c_url.text().strip() or S.DEFAULTS["comfy"]["url"],
                         speak_done=c_say.isChecked(), done_text=c_txt.text().strip(), explain_errors=c_exp.isChecked())
    work["voice"].update(language=code or "auto", model=size.currentData(),
                         ptt_hotkey=ptt.keySequence().toString(QKeySequence.PortableText) or S.DEFAULTS["voice"]["ptt_hotkey"])
    work["theme"] = theme.current()
    for p in work["profiles"]:                          # 密钥：新输入的、或“记住”开关改了要搬家的
        new = typed_keys.get(p["id"])
        moved = old_remember.get(p["id"], p.get("remember_key")) != p.get("remember_key")
        if new or moved:
            if not new:
                was = dict(p, remember_key=old_remember.get(p["id"], True)); new = P.get_key(was)
            P.set_key(p, new or "")
    gone = {x["id"] for x in s["profiles"]} - {x["id"] for x in work["profiles"]}
    P.delete_keys([x for x in s["profiles"] if x["id"] in gone])
    lang_changed = s.get("ui_language", "auto") != ui.currentData()
    work["ui_language"] = ui.currentData()
    S.save(work)
    bus.publish("agents.changed")                       # 名字、头像、能不能用可能变了：对话窗口左栏重画
    if work["active_profile"] != s["active_profile"]:
        bus.publish("agent.switched", profile_id=work["active_profile"])
    if theme.current() != orig_theme:
        bus.publish("ui.theme_changed", name=theme.current())
    if lang_changed:
        bus.publish("ui.language_changed", code=i18n.set_language(ui.currentData()))
    return True
