"""shell 模块：透明、无边框、置顶的小窗口 + 托盘菜单。
不认识 avatar：只接收一个任意的显示组件；换角色、退出都经 bus 发消息。"""
import sys
from cuddlepuff import bus
from cuddlepuff.i18n import t
from cuddlepuff import theme

IMAGE_EXT = (".png", ".jpg", ".jpeg", ".webp", ".bmp", ".gif")


def _image_from(mime):
    """拖进来的东西里第一张本地图片的路径，没有就返回空。"""
    for u in mime.urls() if mime.hasUrls() else []:
        p = u.toLocalFile()
        if p.lower().endswith(IMAGE_EXT):
            return p
    return ""


CHARACTERS = [(f"char.{n}", n) for n in ("c_niang", "bao_mei", "g_mummy", "whale_niang", "gemini_niang", "codex_niang", "grok_niang", "mistral_niang", "qwen_niang")]   # (语言文件里的名字键, 文件夹名)


def create_window(content, size=(360, 420)):
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QWidget, QVBoxLayout

    class Window(QWidget):
        def __init__(self):
            super().__init__(None, Qt.FramelessWindowHint | Qt.WindowStaysOnTopHint | Qt.Tool)
            self.setAttribute(Qt.WA_TranslucentBackground)
            self.resize(*size)
            lay = QVBoxLayout(self); lay.setContentsMargins(0, 0, 0, 0); lay.addWidget(content)
            self._drag = None
            self.menu = None
            self.recorder = None
            self.setAcceptDrops(True)          # 拖图片到桌宠身上
            # 网页组件会吃掉鼠标事件，所以在整个程序层面拦截：窗口里任何地方按住左键都能拖
            from PySide6.QtWidgets import QApplication
            QApplication.instance().installEventFilter(self)
            # 默认放在屏幕右下角
            g = QApplication.primaryScreen().availableGeometry()
            self.move(g.right() - size[0] - 40, g.bottom() - size[1] - 20)

        def dragEnterEvent(self, e):
            if _image_from(e.mimeData()):
                e.acceptProposedAction()

        def dropEvent(self, e):
            img = _image_from(e.mimeData())
            if img:
                e.acceptProposedAction()
                bus.publish("ui.open_chat", image=img, text=t("ask.reverse_prompt"))

        def _dbl_timer(self):
            if not hasattr(self, "_dbl"):
                from PySide6.QtCore import QTimer
                self._dbl = QTimer(self); self._dbl.setSingleShot(True); self._dbl.setInterval(350)
                self._dbl.timeout.connect(lambda: bus.publish("ui.open_chat", image="", text=""))
            return self._dbl

        def eventFilter(self, obj, e):
            from PySide6.QtCore import QEvent
            from PySide6.QtWidgets import QWidget as _W
            if not isinstance(obj, _W) or obj.window() is not self:
                return False
            et = e.type()
            if et in (QEvent.DragEnter, QEvent.DragMove) and obj is not self:   # 网页组件里的拖放也接过来
                if _image_from(e.mimeData()):
                    e.acceptProposedAction(); return True
            if et == QEvent.Drop and obj is not self:
                self.dropEvent(e); return True
            if et == QEvent.MouseButtonPress and e.button() == Qt.RightButton:
                return True                     # 桌宠身上不再弹右键菜单（都在对话窗口左栏底部）
            if et == QEvent.MouseButtonDblClick and e.button() == Qt.LeftButton:   # 双击桌宠：打开对话窗口
                self._drag = None                # 等一下：紧接着第三下就是放彩蛋，不开对话窗口
                self._dbl_timer().start()
                return True
            if et == QEvent.MouseButtonPress and e.button() == Qt.LeftButton:
                if self._dbl_timer().isActive():     # 连点第三下：放视频彩蛋
                    self._dbl_timer().stop(); self._drag = None
                    bus.publish("ui.egg", reason="click")
                    return True
                self._drag = e.globalPosition().toPoint() - self.frameGeometry().topLeft()
                return True
            if et == QEvent.MouseMove and self._drag is not None:
                self.move(e.globalPosition().toPoint() - self._drag)
                return True
            if et == QEvent.MouseButtonRelease and self._drag is not None:
                self._drag = None
                return True
            return False

    return Window()


def create_tray(app, window=None, icon_path=None, extra_actions=(), recorder=None, icon_for=None):
    """任务栏托盘：只留“打开对话、（组装处给的，如设置）、退出”。桌宠身上不再有右键菜单——
    换角色、状态试看、截图提问、设置、退出都在对话窗口左栏底部。"""
    from PySide6.QtGui import QIcon
    from PySide6.QtWidgets import QSystemTrayIcon, QMenu, QStyle
    icon = QIcon(icon_path) if icon_path else app.style().standardIcon(QStyle.SP_ComputerIcon)
    tray = QSystemTrayIcon(icon, app)
    if icon_for is not None:        # 托盘图标跟着当前角色换成它的小头像
        bus.subscribe("avatar.set_character", lambda name: tray.setIcon(QIcon(icon_for(name))))
    def build_menu():
        """按当前语言建菜单；换语言、换风格时整份重建。"""
        menu = QMenu(); menu.setStyleSheet(theme.window_qss())
        menu.addAction(t("menu.open_chat"), lambda: bus.publish("ui.open_chat", image="", text=""))
        for key, fn in extra_actions:        # 组装处传进来的菜单项：(语言文件里的键, 函数)，shell 不认识别的模块
            menu.addAction(t(key), fn)
        menu.addSeparator()
        menu.addAction(t("menu.quit"), app.quit)
        tray.setContextMenu(menu)
        tray._menu = menu                    # 托盘不接管菜单，自己留着引用
        return menu

    tray._menu = build_menu()
    if window is not None:
        window.tray_menu = tray._menu
    bus.subscribe("ui.language_changed", lambda code: build_menu())
    bus.subscribe("ui.theme_changed", lambda name: build_menu())
    tray.activated.connect(lambda reason: bus.publish("ui.open_chat", image="", text="")
                           if reason == QSystemTrayIcon.Trigger else None)   # 单击托盘图标也打开对话
    if window is not None:
        window.recorder = recorder
    tray.setToolTip("Cuddlepuff")
    tray.show()
    return tray


_NO_WINDOW = 0x08000000 if sys.platform == "win32" else 0   # CREATE_NO_WINDOW：后台跑的命令不弹黑窗口


def ensure_desktop_shortcut(target, icon, name="Cuddlepuff"):
    """Windows：桌面上没有 Cuddlepuff 快捷方式就建一个（指向启动脚本，最小化运行）。已有就不动。"""
    import subprocess
    from pathlib import Path
    if sys.platform != "win32":
        return False
    desktop = Path.home() / "Desktop"
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-Command", "[Environment]::GetFolderPath('Desktop')"],
                             capture_output=True, text=True, timeout=15, creationflags=_NO_WINDOW).stdout.strip()
        desktop = Path(out) if out else desktop
    except Exception:
        pass
    lnk = desktop / f"{name}.lnk"
    if lnk.exists():
        return False
    q = lambda x: "'" + str(x).replace("'", "''") + "'"     # PowerShell 单引号字面量，路径里有空格也不怕
    ps = (f"$s=(New-Object -ComObject WScript.Shell).CreateShortcut({q(lnk)});$s.TargetPath={q(target)};"
          f"$s.WorkingDirectory={q(Path(target).parent)};$s.IconLocation={q(icon)};$s.WindowStyle=7;$s.Save()")
    r = subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True, text=True, timeout=30,
                       creationflags=_NO_WINDOW)
    return r.returncode == 0


def _instance_key(name="Cuddlepuff"):
    import getpass
    return f"{name}-{getpass.getuser()}"


def claim_single_instance(key=None):
    """只开一个：已经有桌宠在运行，就通知它一声并返回 None（调用方随即退出）；
    否则占住本机通道并返回它（要一直留着，程序退出时自动释放）。"""
    from PySide6.QtNetwork import QLocalServer, QLocalSocket
    key = key or _instance_key()
    sock = QLocalSocket()
    sock.connectToServer(key)
    if sock.waitForConnected(500):
        sock.write(b"show")
        sock.flush()
        sock.waitForBytesWritten(500)
        sock.disconnectFromServer()
        return None
    QLocalServer.removeServer(key)      # 上次异常退出留下的旧通道
    server = QLocalServer()
    server.listen(key)
    return server


def wake_on_second_launch(server, window):
    """又双击了一次：把已开的这只拿到前面，并发消息让它打招呼。"""
    def on_new():
        c = server.nextPendingConnection()
        if c is not None:
            c.disconnected.connect(c.deleteLater)
        window.show(); window.raise_(); window.activateWindow()
        bus.publish("app.already_running")
    server.newConnection.connect(on_new)
