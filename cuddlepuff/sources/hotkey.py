"""sources 的一部分：按住型全局快捷键（按下 → on_down，松开 → on_up）。只在 Windows 上有。
Windows 的全局快捷键只报“按下”，不报“松开”：按下以后每 40 毫秒看一次那个键还按着没有，松开了就报 on_up。"""
import sys

MOD = {"ctrl": 0x2, "control": 0x2, "alt": 0x1, "shift": 0x4, "win": 0x8, "meta": 0x8}
MOD_NOREPEAT = 0x4000
VK_NAMES = {"space": 0x20, "tab": 0x09, "enter": 0x0D, "return": 0x0D, "esc": 0x1B, "escape": 0x1B,
            "ins": 0x2D, "insert": 0x2D, "del": 0x2E, "delete": 0x2E, "home": 0x24, "end": 0x23,
            "pgup": 0x21, "pageup": 0x21, "pgdown": 0x22, "pagedown": 0x22}
_ids = [0xC0E0]


def parse(combo):
    """"Ctrl+Alt+V" → (修饰键位, 虚拟键码)；认不出返回 None。"""
    parts = [p.strip().lower() for p in (combo or "").split("+") if p.strip()]
    if not parts:
        return None
    mods, key = 0, parts[-1]
    for p in parts[:-1]:
        if p not in MOD:
            return None
        mods |= MOD[p]
    if len(key) == 1 and key.isalnum():
        vk = ord(key.upper())
    elif key in VK_NAMES:
        vk = VK_NAMES[key]
    elif key.startswith("f") and key[1:].isdigit() and 1 <= int(key[1:]) <= 24:
        vk = 0x70 + int(key[1:]) - 1
    else:
        return None
    return mods, vk


def register_hold(app, combo, on_down, on_up):
    """注册按住型全局快捷键。成功返回 True（快捷键被别的程序占了、或不是 Windows 返回 False）。"""
    parsed = parse(combo)
    if sys.platform != "win32" or parsed is None:
        return False
    import ctypes
    from ctypes import wintypes
    from PySide6.QtCore import QAbstractNativeEventFilter, QTimer
    mods, vk = parsed
    hid = _ids[0]; _ids[0] += 1
    if not ctypes.windll.user32.RegisterHotKey(None, hid, mods | MOD_NOREPEAT, vk):
        return False
    state = {"held": False}
    timer = QTimer(); timer.setInterval(40)

    def poll():
        if not (ctypes.windll.user32.GetAsyncKeyState(vk) & 0x8000):   # 那个键松开了
            timer.stop(); state["held"] = False; on_up()
    timer.timeout.connect(poll)

    class F(QAbstractNativeEventFilter):
        def nativeEventFilter(self, etype, msg):
            if etype == b"windows_generic_MSG":
                m = wintypes.MSG.from_address(int(msg))
                if m.message == 0x0312 and m.wParam == hid and not state["held"]:   # WM_HOTKEY
                    state["held"] = True; on_down(); timer.start()
                    return True, 0
            return False, 0

    f = F(); app.installNativeEventFilter(f)
    register_hold._keep = getattr(register_hold, "_keep", []) + [(f, timer)]   # 不让它们被回收
    return True
