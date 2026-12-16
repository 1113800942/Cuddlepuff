"""settings 模块：读写用户设置（存在用户自己电脑上：Windows %APPDATA%\\Cuddlepuff\\settings.json）。
连接档案（AI 小伙伴）见 profiles.py，设置窗口见 window.py。旧版“大脑”三种接法：
  openai —— 本地模型或 API：填兼容 OpenAI 格式的地址（如 http://127.0.0.1:8000/v1）、模型名，API 密钥可空
  cli    —— 本机命令行工具：填调用命令，{prompt} 处换成问题，例如  claude -p {prompt}
密钥只存在本机设置文件里，不打印、不上传。"""
import json, os
from pathlib import Path
from cuddlepuff import bus, i18n
from cuddlepuff.i18n import t

DEFAULTS = {
    "character": "c_niang",
    "ui_language": "auto",           # auto=跟系统语言；也可选 en、zh …（有语言文件的）
    "theme": "cream",                # 预制风格：cream 奶油糖果 / sea 海盐汽水 / night 夜间软糖
    "profiles": [],                  # 连接档案（AI 小伙伴），见 settings/profiles.py；密钥不在这里
    "hidden_featured": [],           # 用户点 × 收起的主流“未设置”卡片
    "active_profile": "",            # 正在用的档案 id
    "skills_on": [],                 # 技能库里勾上的技能（文件夹名）；所有对话共用（2026-12-15 用户）
    "legal_agreed": 0,               # 同意过的使用协议版本（cuddlepuff/legal 的 VERSION）；0＝还没同意过，第一次打开会问
    "comfy": {
        "enabled": True,
        "url": "http://127.0.0.1:8188",
        "speak_done": True,            # 跑完语音提醒
        "done_text": "",              # 空=用界面语言的默认提醒语
        "explain_errors": True,        # 出错时把报错交给大脑解释
    },
    "voice": {
        "language": "auto",     # auto=自动识别；也可填 zh、en、ja、ko、es、fr、de …（Whisper 支持 99 种）
        "model": "small",       # tiny / base / small / medium / large-v3
        "model_dir": "",        # 空=放在设置文件旁边的 models 文件夹
        "ptt_hotkey": "Ctrl+Alt+V",   # 按住说话的快捷键（用户 2026-12-11 定；Ctrl+Alt+空格 和切输入法太近）
    },
    "brain": {
        "mode": "cli",          # cli | openai（本地模型和云端 API 都走 openai 兼容格式）
        "kind": "cli",          # 旧版字段（已改用连接档案），只为迁移保留
        "base_url": "http://127.0.0.1:8000/v1",
        "model": "",
        "api_key": "",
        "cli_command": "claude -p {prompt}",
        "cli_continue": "--continue",   # 续接上一轮会话时追加的参数（Claude Code 是 --continue）
        "continue_session": True,
        "system_prompt": "",          # 空=用界面语言的默认说明（用户用什么语言问就用什么语言答）
    },
}


def path():
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "Cuddlepuff" / "settings.json"


def voice_settings():
    v = load()["voice"]
    if not v.get("model_dir"):
        v["model_dir"] = str(path().parent / "models" / "whisper")
    return v


def _merge(d, default):
    out = dict(default)
    for k, v in (d or {}).items():
        out[k] = _merge(v, default[k]) if isinstance(default.get(k), dict) and isinstance(v, dict) else v
    return out


# 旧版写死的中文默认值：读到原样未改的就当作“没填”，改用界面语言的默认文字
_OLD_DEFAULTS = {("comfy", "done_text"): "图跑完啦",  # i18n-ok：旧版存下的值，只用来比对，不显示
                 ("brain", "system_prompt"): "你是住在用户桌面上的小宠物助手，回答简短、口语化，用中文。"}  # i18n-ok


def load():
    try:
        s = _merge(json.loads(path().read_text(encoding="utf-8")), DEFAULTS)
    except (OSError, ValueError):
        s = _merge({}, DEFAULTS)
    for (sec, key), old in _OLD_DEFAULTS.items():
        if s[sec].get(key) == old:
            s[sec][key] = ""
    if not s["profiles"]:            # 旧版只有一套“大脑”设置：自动拆成连接档案，存一次
        s = _migrate_to_profiles(s)
    from cuddlepuff.settings import profiles
    if not all("provider" in p for p in s["profiles"]):     # 旧样式（每种接法一张卡）→ 每家一张卡
        s["profiles"], s["active_profile"] = profiles.upgrade(s["profiles"], s["active_profile"])
        if path().exists():
            save(s)
    s["profiles"], s["active_profile"], dup = profiles.dedupe(s["profiles"], s["active_profile"])
    if dup and path().exists():                              # 每家只留一张卡（以前滚轮会把卡悄悄改成别家，造成重复）
        save(s)
    if any([profiles.repair(p) for p in s["profiles"]]) and path().exists():
        save(s)                      # 预设程序的旧路径失效了：已按预设重新找到并填好
    return s


def _migrate_to_profiles(s):
    from cuddlepuff.settings import profiles
    lst, active, old_key = profiles.migrate(s["brain"])
    s["profiles"], s["active_profile"] = lst, active
    if old_key and any(profiles.get_key(p) for p in lst):
        s["brain"]["api_key"] = ""   # 旧版明文存在文件里的密钥已挪进系统保管处，从文件里删掉
    if path().exists():
        save(s)
    return s


def active_profile(s=None):
    s = s or load()
    return next((p for p in s["profiles"] if p["id"] == s["active_profile"]), s["profiles"][0])


def active_brain():
    """给 brain 模块的当前默认那家的接法。"""
    return brain_for("")


def workdir():
    """AI 们干活的专门文件夹（用户 2026-12-11 定：“文档”下的 Cuddlepuff）。
    命令行和 ACP 都在这里启动：不在桌宠的程序文件夹里跑，AI 就读不到桌宠项目自己的文件，生成的图和文件也都放这里。"""
    import os
    docs = None
    if os.name == "nt":
        try:                                              # “文档”可能被挪到别的盘或 OneDrive：问系统
            import ctypes
            from ctypes import wintypes
            buf = ctypes.create_unicode_buffer(wintypes.MAX_PATH)
            if ctypes.windll.shell32.SHGetFolderPathW(None, 5, None, 0, buf) == 0:   # 5 = CSIDL_PERSONAL（文档）
                docs = Path(buf.value)
        except Exception:
            docs = None
    d = (docs or Path.home() / "Documents") / "Cuddlepuff"
    try:
        d.mkdir(parents=True, exist_ok=True)
    except OSError:
        d = Path.home()
    return d


def brain_for(pid):
    """给 brain 模块某一家（档案 id；空＝当前默认那家）的接法（brain 不认识档案，只认这几个字段）；
    密钥从保管处或内存取。"""
    from cuddlepuff.settings import profiles
    s = load(); b = s["brain"]
    p = next((x for x in s["profiles"] if x["id"] == pid), None) if pid else None
    p = p or active_profile(s)
    use_cli = p.get("mode") == "cli" and profiles.has_cli(p)
    key = profiles.get_key(p)
    acp = profiles.acp_command(p)
    return {"mode": "acp" if acp else ("cli" if use_cli else "openai"), "acp_command": acp,
            "acp_env": profiles.acp_env(p, key) if acp else {},
            "cli_command": p.get("cli_command", ""),
            "cli_continue": p.get("cli_continue", ""), "cli_continue_command": p.get("cli_continue_command", ""),
            "base_url": p.get("base_url", ""), "model": profiles.api_model(p), "api_key": key,
            "default_model": profiles.PROVIDERS.get(p.get("provider"), {}).get("model", ""),   # 模型留空时用
            "project": p.get("project", "") if profiles.needs_project(p) else "",
            "continue_session": b.get("continue_session", True), "system_prompt": b.get("system_prompt", ""),
            "label": agent_label(p), "workdir": str(workdir()), "acp_options": profiles.acp_options(p),
            "skills_on": list(s.get("skills_on") or [])}   # 技能库里勾上的（brain 交给进来的 AI）


ROOT = Path(__file__).resolve().parents[2]


def characters():
    """自带角色（有小头像图的）：[(角色文件夹名, 头像图路径)]。"""
    d = ROOT / "characters"
    return [(p.name, str(p / "icon.png")) for p in sorted(d.iterdir()) if (p / "icon.png").is_file()] if d.is_dir() else []


def avatar_path(p):
    """这家的头像图：avatar 为 "char:角色名" 用自带角色的小头像；"file:路径" 用用户自己的图；空＝写首字母（返回空）。"""
    a = p.get("avatar") or ""
    if a.startswith("char:"):
        f = ROOT / "characters" / a[5:] / "icon.png"
        return str(f) if f.is_file() else ""
    if a.startswith("file:"):
        return a[5:] if Path(a[5:]).is_file() else ""
    return ""


def store_avatar_file(pid, src):
    """用户自己选的图：居中裁成正方形、缩到 256，存一份到设置文件夹的 avatars 里（原图挪走也不丢）。返回存好的路径。"""
    from PySide6.QtGui import QImage
    from PySide6.QtCore import Qt
    img = QImage(str(src))
    if img.isNull():
        return ""
    side = min(img.width(), img.height())
    img = img.copy((img.width() - side) // 2, (img.height() - side) // 2, side, side).scaled(
        256, 256, Qt.KeepAspectRatio, Qt.SmoothTransformation)
    d = path().parent / "avatars"; d.mkdir(parents=True, exist_ok=True)
    f = d / f"{pid}.png"; img.save(str(f), "PNG")
    return str(f)


def set_avatar(pid, choice):
    """换头像：choice 为 ""（首字母）、"char:角色名"、或 "file:用户选的图片路径"（会复制裁好存起来）。"""
    s = load(); p = next((x for x in s["profiles"] if x["id"] == pid), None)
    if p is None:
        return
    if choice.startswith("file:"):
        stored = store_avatar_file(pid, choice[5:])
        if not stored:
            return
        choice = "file:" + stored
    p["avatar"] = choice; save(s)
    bus.publish("agents.changed")


def set_text_scale(z):
    """全部窗口的文字大小倍数（对话窗口的 A−/A+、设置“外观”页都改它），存起来，下次打开还是这么大。"""
    s = load(); s["text_scale"] = z; save(s)


def voice_of(pid=""):
    """这一家用哪个声音（空 pid＝当前默认那家）：空＝默认；"k:<号>"；"clone:<文件夹>"。朗读模块经组装处来问。"""
    s = load(); pid = pid or s.get("active_profile", "")
    p = next((x for x in s["profiles"] if x["id"] == pid), None)
    return (p or {}).get("voice", "")


def set_voice(pid, voice):
    """对话窗口左栏右键换声音。"""
    s = load(); p = next((x for x in s["profiles"] if x["id"] == pid), None)
    if p is None:
        return
    p["voice"] = voice or ""; save(s)
    bus.publish("agents.changed")


def set_model(pid, config_id, value):
    """右键菜单换模型 / 思考深度：API 接法改档案里的模型名（下一句就用）；ACP 接法记下来，开新会话时也用它。"""
    s = load(); p = next((x for x in s["profiles"] if x["id"] == pid), None) or (active_profile(s) if not pid else None)
    if p is None:
        return
    if p.get("mode") == "api" and config_id == "model":
        p["model"] = value
    else:
        p.setdefault("acp_options", {})[config_id] = value
    save(s)
    bus.publish("agents.changed")


def usable_agents():
    """对话窗口左边那排头像：只列设置好、能直接用的 AI。[{id, name, label}]"""
    from cuddlepuff.settings import profiles
    s = load(); out = []
    for p in s["profiles"]:
        if profiles.is_usable(p):
            out.append({"id": p["id"], "name": p.get("name") or "?", "label": agent_label(p), "avatar": avatar_path(p),
                        "voice": p.get("voice", ""),
                        "local": p.get("provider") == "local"})   # 本地模型卡：右键菜单多一项“腾出显存”（2026-12-15）
    return out


def agent_label(p):
    """对话里标出是谁答的：卡片名字 · 接法（命令行 / API）· 模型。"""
    from cuddlepuff.i18n import t
    parts = [p.get("name") or "?", t("profile.mode_cli" if p.get("mode") == "cli" else "profile.mode_api")]
    if p.get("mode") == "api" and p.get("model"):
        parts.append(p["model"])
    return " · ".join(parts)


def set_active(pid):
    """切换正在用的 AI 小伙伴（右键菜单或设置里），并通知 brain 重新开始会话。"""
    s = load()
    if any(p["id"] == pid for p in s["profiles"]) and s["active_profile"] != pid:
        s["active_profile"] = pid; save(s)
        bus.publish("agent.switched", profile_id=pid)


def save(data):
    p = path(); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def window_geom():
    """设置窗口上次的位置和大小 [x, y, w, h]（没有就 None）。存在 settings.json 旁边的 settings_window.json，
    不进 settings.json：按「取消」关窗口也要记住（2026-12-12 用户定）。"""
    try:
        g = json.loads((path().parent / "settings_window.json").read_text(encoding="utf-8")).get("geom")
        return [int(v) for v in g] if isinstance(g, list) and len(g) == 4 else None
    except (OSError, ValueError, TypeError, AttributeError):
        return None


def save_window_geom(geom):
    try:
        p = path().parent; p.mkdir(parents=True, exist_ok=True)
        (p / "settings_window.json").write_text(json.dumps({"geom": [int(v) for v in geom]}), encoding="utf-8")
    except (OSError, ValueError, TypeError):
        pass


def edit_dialog(parent=None, voice_choices=None):   # i18n-fresh：新样式设置窗口每次打开都新建（见 settings/window.py）
    from cuddlepuff.settings import window
    return window.open_window(parent, voice_choices=voice_choices)


def _place_away(dlg, pet):
    """把对话框放到桌宠左边，不和它重叠。"""
    if pet is None:
        return
    g = pet.frameGeometry()
    dlg.move(max(0, g.left() - dlg.width() - 20), max(0, g.top()))
