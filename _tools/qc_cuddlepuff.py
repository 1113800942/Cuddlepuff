#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
Cuddlepuff 桌宠质检脚本（依据《桌宠 App 大纲》2026-12-09 版）

用法：
    python qc_cuddlepuff.py <项目文件夹>
    python qc_cuddlepuff.py <项目文件夹> --character <角色PSD或角色文件夹>
    python qc_cuddlepuff.py <项目文件夹> --forbid <小肥猴源码文件夹>   # 查有没有抄它的代码
    python qc_cuddlepuff.py --character <角色PSD>                       # 只检查角色文件

规则：
  - 每一项都标明对应大纲的哪一节。
  - 自动项（AUTO）由程序检查：FAIL 必须修好；WARN 要人看一眼确认。
  - 人工项（MANUAL）程序查不了，写进报告里的验收表，由人实际操作后打勾。
  - 有任何 AUTO 项 FAIL，脚本退出码为 1，不能交付、不能发布。
  - 报告写到 <项目文件夹>/qc_report.md（只查角色时写到当前目录）。

角色检查需要 psd-tools：pip install psd-tools
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path

# ---------------------------------------------------------------------------
# 约定（大纲没写死的文件名，先按这里约定；写代码前要确认，改这里即可）
# ---------------------------------------------------------------------------
CONVENTIONS = {
    "launcher_windows": "Cuddlepuff.bat",     # 方案 A：Windows 双击启动脚本（桌面快捷方式同名）
    "launcher_mac": "Cuddlepuff.command",     # 方案 A：Mac 双击启动脚本
    "readme_names": ["README.md", "README_zh.md", "使用说明.md"],
    "vendor_dirs": ["vendor", "third_party"],  # 第三方原样代码放这里，不参与“混淆”检查
    "characters_dir": "characters",           # 自带角色：characters/<名字>/ 下放 PSD + 参数 JSON
    "skip_dirs": ["_tools", "_work", "video_clips", ".git", ".venv", "venv", "__pycache__", "node_modules", ".uv", ".idea", ".vscode", "agents", "runtime", "models"],   # agents/：npm 装的第三方连接小程序；runtime/：firstrun 下载的便携 Node；models/：随包的朗读模型（都不是本项目代码，也不进仓库）
    # 整体结构：六个模块各一个文件夹，放在 package 下；模块之间只能经 bus 和 contracts 说话
    "package": "cuddlepuff",
    "modules": ["shell", "avatar", "brain", "sources", "display", "settings", "chat", "speech"],
    "shared": ["bus", "contracts", "i18n", "theme"],            # 所有模块都可以用的公共部分（i18n：界面文字的语言文件）
    "i18n_dir": "cuddlepuff/i18n",                     # 语言文件在 locales/<代码>.json，en.json 是底
    "contract_file": "cuddlepuff/contracts/events.json",  # 消息清单：{"事件名": {"fields": {...}, "desc": "..."}}
    "tests_dir": "tests",                              # 每个模块至少一个 tests/test_<模块名>*.py
    # 视频彩蛋：characters/<角色>/eggs/ 下放透明背景 .webm，外加一张 idle.png（2.5D 待机姿势截图，用来比首尾帧）
    "eggs_dir": "eggs",
    # 用户批准的例外：{角色文件夹名: {检查编号: 理由}}；命中时报告写“已批准例外”，不算问题
    "approved_exceptions": {
        "bao_mei": {"F-9": "深棕头发保留，用户 2026-12-10 批准"},
        # F-6 的值写允许缺的核心层；只有这些缺才算例外，缺别的照样不通过
        "g_mummy": {"F-6": ["前发", "后发", "眉毛"]},  # 木乃伊没头发、用户不要眉毛，2026-12-10 批准
    },
}

# See-through 输出与 Anime2.5DRig 认得的图层名（小写比较；_l/_r 和 _数字 后缀会去掉再比）
SEETHROUGH_LAYERS = {
    "back hair", "front hair", "side hair", "face", "neck", "ears", "earwear", "nose",
    "mouth", "mouth_open", "mouth_close", "eyebrow", "eyelash", "eyewhite", "irides",
    "eye_close", "eye_close2", "eyewear", "headwear", "topwear", "bottomwear", "legwear",
    "footwear", "handwear", "tail", "wings", "objects", "facedetail",
}
REQUIRED_LAYERS = [  # 缺了动画会明显出问题的核心层
    ("face", ["face"]),
    ("前发", ["front hair"]),
    ("后发", ["back hair"]),
    ("眼白", ["eyewhite"]),
    ("瞳孔", ["irides"]),
    ("睫毛", ["eyelash"]),
    ("眉毛", ["eyebrow"]),
    ("嘴", ["mouth", "mouth_open", "mouth_close"]),
]

CODE_EXT = {".py", ".js", ".mjs", ".ts", ".html", ".css", ".json", ".toml", ".bat", ".cmd", ".command", ".sh", ".ps1"}
BINARY_EXT = {".exe", ".dll", ".so", ".dylib", ".pyd", ".pyc", ".pyo", ".msi", ".dmg", ".pkg", ".app", ".bin", ".jar", ".class"}

results = []  # (id, 大纲章节, 级别 PASS/FAIL/WARN/INFO, 说明)


def add(cid, section, level, msg):
    results.append((cid, section, level, msg))


def walk_files(root):
    skip = set(CONVENTIONS["skip_dirs"])
    for dp, dns, fns in os.walk(root):
        dns[:] = [d for d in dns if d not in skip]
        for fn in fns:
            yield Path(dp) / fn


def is_vendor(path, root):
    rel = path.relative_to(root).parts
    return bool(rel) and rel[0] in CONVENTIONS["vendor_dirs"]


def read_text(p):
    try:
        return p.read_text(encoding="utf-8", errors="replace")
    except Exception:
        return ""


def grep(files, pattern, flags=re.I):
    rx = re.compile(pattern, flags)
    hits = []
    for p, text in files:
        for i, line in enumerate(text.splitlines(), 1):
            if rx.search(line):
                hits.append(f"{p}:{i}: {line.strip()[:120]}")
    return hits


def fmt_hits(hits, n=8):
    more = f"\n    …另有 {len(hits) - n} 处" if len(hits) > n else ""
    return "\n    " + "\n    ".join(hits[:n]) + more


# ---------------------------------------------------------------------------
# 项目检查
# ---------------------------------------------------------------------------
def check_project(root, forbid_dir=None):
    all_files = list(walk_files(root))
    own_code = [(p.relative_to(root), read_text(p)) for p in all_files
                if p.suffix.lower() in CODE_EXT and not is_vendor(p, root)]
    py_code = [(p, t) for p, t in own_code if p.suffix == ".py"]
    readmes = [root / n for n in CONVENTIONS["readme_names"] if (root / n).exists()]
    readme_text = "\n".join(read_text(p) for p in readmes)

    check_structure(root)
    check_i18n(root)

    # ---- 运行与安装形式（方案 A）----
    sec = "运行与安装形式"
    bins = [str(p.relative_to(root)) for p in all_files if p.suffix.lower() in BINARY_EXT]
    add("A1", sec, "FAIL" if bins else "PASS",
        "不做来历不明的编译文件：发现编译/二进制文件" + fmt_hits(bins) if bins else "没有夹带编译/二进制文件（exe、dll、pyc 等）")

    pyproject = read_text(root / "pyproject.toml")
    ok_pyside = "pyside6" in pyproject.lower() and any("PySide6" in t for _, t in py_code)
    add("A2", sec, "PASS" if ok_pyside else "FAIL", "界面用 PySide6（pyproject.toml 依赖 + 代码里 import）" + ("" if ok_pyside else "：没找到"))

    has_lock = (root / "uv.lock").exists()
    add("A3", sec, "PASS" if has_lock and pyproject else "FAIL", "用 uv 管环境：需要 pyproject.toml 和 uv.lock" + ("" if has_lock and pyproject else "：缺文件"))

    for key, label in (("launcher_windows", "Windows"), ("launcher_mac", "Mac")):
        f = root / CONVENTIONS[key]
        t = read_text(f) if f.exists() else ""
        ok = f.exists() and "uv" in t
        add("A4" + label[0], sec, "PASS" if ok else "FAIL",
            f"{label} 双击启动脚本 {CONVENTIONS[key]} 存在且通过 uv 启动" + ("" if ok else "：缺少或没用 uv"))

    shortcut = grep(own_code, r"shortcut|\.lnk|快捷方式|Desktop")
    named = grep(own_code, r"Cuddlepuff\.lnk|Cuddlepuff\.command|['\"]Cuddlepuff['\"]")
    add("A5", sec, "PASS" if shortcut and named else "WARN", "第一次运行在桌面建快捷方式，名字叫 Cuddlepuff（不能叫 start，免得和桌面上别的启动文件混）" + ("" if shortcut and named else "：代码里没找到，请确认"))

    obf = grep(own_code, r"(exec|eval)\s*\(\s*(base64|zlib|marshal|codecs|bytes\.fromhex|__import__)")
    longl = [f"{p}:{i}" for p, t in py_code for i, l in enumerate(t.splitlines(), 1) if len(l) > 400]
    add("A6", sec, "FAIL" if obf or longl else "PASS",
        ("源码必须可读：发现解码后执行或超长行" + fmt_hits(obf + longl)) if obf or longl else "源码可读：没有解码执行、没有超长混淆行")

    mac_note = re.search(r"未实测|理论支持|untested", readme_text, re.I)
    add("A7", "已定·支持系统", "PASS" if mac_note else "FAIL",
        "说明里注明 Mac“理论支持、未实测”" + ("" if mac_note else "：README 里没找到"))

    # ---- 合规边界 ----
    sec = "合规边界"
    cred = grep(own_code, r"\.credentials\.json|[/\\]\.claude[/\\]|[/\\]\.codex[/\\]|auth\.json|keychain|find-generic-password|CLAUDE_CODE_OAUTH_TOKEN|oauth_token|refresh_token|session_key")
    add("B1", sec, "FAIL" if cred else "PASS",
        ("不读取、不转存任何登录凭证：发现可疑代码" + fmt_hits(cred)) if cred else "没有读取 Claude / Codex 等登录凭证的代码")

    login = grep(own_code, r"claude\.ai/oauth|console\.anthropic\.com/oauth|auth\.openai\.com|chatgpt\.com/backend-api|login with (claude|chatgpt)|用.{0,4}(Claude|ChatGPT).{0,4}登录")
    add("B2", sec, "FAIL" if login else "PASS",
        ("不做“用 Claude / ChatGPT 账号登录”：发现" + fmt_hits(login)) if login else "没有“用 Claude / ChatGPT 账号登录”的代码")

    expose = grep(own_code, r"0\.0\.0\.0|host\s*=\s*['\"]['\"]|INADDR_ANY")
    add("B3", sec, "FAIL" if expose else "PASS",
        ("不把订阅包装成服务给别人用：发现对外监听" + fmt_hits(expose)) if expose else "本地服务只监听本机，不对外开放")

    tele = grep(own_code, r"sentry|mixpanel|posthog|google-analytics|googletagmanager|segment\.io|amplitude|(?<!DISABLE_)telemetry")   # 关掉遥测的开关（DISABLE_TELEMETRY）不算
    add("B4", sec, "FAIL" if tele else "PASS",
        ("不偷信息：发现统计/上报代码" + fmt_hits(tele)) if tele else "没有统计、上报类代码")

    urls = grep([(p, t) for p, t in own_code if p.suffix != ".json" or "config" in str(p).lower()],
                r"https?://(?!127\.0\.0\.1|localhost|\[::1\])[A-Za-z0-9.-]+\.[a-z]{2,}")
    add("B5", sec, "WARN" if urls else "PASS",
        ("代码里写死的外部网址，请逐个确认是“用户可改的默认值或文档链接”，不是偷偷连接" + fmt_hits(urls, 12)) if urls else "代码里没有写死的外部网址")

    promo = grep([(Path(str(p)), read_text(p)) for p in readmes], r"免.{0,3}API.{0,3}费|不用.{0,3}付.{0,3}API|省.{0,3}API|白嫖|代替.{0,3}API|instead of (an )?API|no API (fees|cost)")
    add("B6", sec, "FAIL" if promo else "PASS",
        ("宣传不把订阅额度当卖点：README 里有" + fmt_hits(promo)) if promo else "README 没把订阅额度当卖点")

    # ---- 大脑接入方式 ----
    sec = "大脑接入方式"
    for cid, name, pat in (("C1", "本地模型（兼容 OpenAI 格式，填本机地址）", r"/v1|chat/completions|base_url"),
                           ("C2", "API 密钥（用户填地址和密钥）", r"api_key|apikey|Authorization"),
                           ("C3", "本机命令行工具（用户填调用命令）", r"subprocess|QProcess")):
        h = grep(py_code, pat)
        add(cid, sec, "PASS" if h else "FAIL", f"{name}：" + ("代码里有" if h else "代码里没找到"))

    shell = grep(py_code, r"shell\s*=\s*True")
    add("C4", sec, "FAIL" if shell else "PASS",
        ("调用命令行不能用 shell=True（防止命令被拼接篡改）" + fmt_hits(shell)) if shell else "调用命令行没有用 shell=True")

    bypass = grep(own_code, r"dangerously-skip-permissions|bypassPermissions|dangerously-bypass-approvals|--yolo|--full-auto")
    add("C5", "权限与对话", "FAIL" if bypass else "PASS",
        ("权限不加不减，不能替用户跳过确认：发现" + fmt_hits(bypass)) if bypass else "没有跳过权限确认的参数")

    resume = grep(py_code, r"--resume|--continue|resume|session_id")
    add("C6", "权限与对话", "PASS" if resume else "WARN", "支持续接上一轮会话" + ("" if resume else "：代码里没找到续接参数，请确认"))

    leak = grep(py_code, r"(print|log\w*|logger\.\w+)\s*\(.*(api_key|apikey|token|secret)")
    add("C7", sec, "FAIL" if leak else "PASS",
        ("密钥不能打印进日志" + fmt_hits(leak)) if leak else "没有把密钥打印到日志")

    # ---- ComfyUI 陪跑功能 ----
    sec = "ComfyUI 陪跑功能"
    # ComfyUI 的实时进度只推给提交任务的网页，外部用 /api/jobs 轮询拿状态（2026-12-10 实测后改）
    ws = grep(py_code, r"/api/jobs|/ws\b|websocket|QWebSocket")
    add("D1", sec, "PASS" if ws else "FAIL", "从 ComfyUI 拿运行/完成/报错状态（/api/jobs 轮询或 WebSocket）" + ("" if ws else "：没找到"))
    port = grep(own_code, r"8188")
    add("D2", sec, "PASS" if port else "WARN", "默认地址 127.0.0.1:8188（可在设置里改）" + ("" if port else "：没找到默认值"))
    grab = grep(py_code, r"grabWindow|ImageGrab|import mss|screencapture|desktopCapturer|QScreen\.grab")
    grab_files = sorted({h.split(":")[0] for h in grab})
    hotkey = grep(py_code, r"hotkey|shortcut|QShortcut|keyboard\.add_hotkey|pynput|RegisterHotKey")
    lvl = "PASS" if grab and len(grab_files) <= 1 and hotkey else ("FAIL" if not grab else "WARN")
    add("D3", sec, lvl, "框选就能问：截屏代码只在一个文件里、并且有快捷键触发"
        + (f"（截屏代码在：{', '.join(grab_files)}）" if grab else "：没找到截屏代码"))

    # ---- 形象与换皮 ----
    sec = "形象与换皮"
    rig_lic = [p for p in all_files if "anime2.5drig" in str(p).lower().replace("_", ".") and "license" in p.name.lower()]
    rig_code = [p for p in all_files if p.name in ("rigger.js", "runtime.js", "renderer.js")]
    add("E1", sec, "PASS" if rig_code and rig_lic else "FAIL",
        "驱动用 Anime2.5DRig，并随附它的 MIT 许可证" + ("" if rig_code and rig_lic else "：缺引擎文件或许可证"))
    webview = grep(py_code, r"QWebEngineView|QtWebEngine")
    add("E2", sec, "PASS" if webview else "FAIL", "引擎在 PySide6 的网页组件（QWebEngine）里运行" + ("" if webview else "：没找到"))
    seq = grep(own_code, r"sprite.?sheet|序列帧|frame_sequence")
    add("E3", sec, "WARN" if seq else "PASS", ("大纲定了不做序列帧：发现疑似序列帧代码，请确认" + fmt_hits(seq)) if seq else "没有序列帧动画代码")

    marks = grep(own_code, r"小肥猴|feihou|三层楼的小肥猴|表演层（引擎")
    add("E4", sec, "FAIL" if marks else "PASS",
        ("表演层自己写，不用小肥猴的代码：发现它的标记" + fmt_hits(marks)) if marks else "没有小肥猴代码的标记")
    if forbid_dir:
        copied = copied_lines(root, Path(forbid_dir))
        add("E5", sec, "FAIL" if copied else "PASS",
            ("和小肥猴源码有成段相同的代码" + fmt_hits(copied)) if copied else "和小肥猴源码没有成段相同的代码")
    else:
        add("E5", sec, "INFO", "没给 --forbid（小肥猴源码文件夹），跳过逐行比对")

    cdir = root / CONVENTIONS["characters_dir"]
    # 用户自己导入的形象（u_…）和导入时的临时文件夹（tmp…）不打进发布包，不按自带角色查（2026-12-12 用户定）
    chars = [d for d in cdir.iterdir() if d.is_dir() and not d.name.startswith(("u_", "tmp"))] if cdir.is_dir() else []
    add("E6", sec, "PASS" if chars else "FAIL", f"自带角色放在 {CONVENTIONS['characters_dir']}/ 下：" + (f"{len(chars)} 个" if chars else "一个都没有"))
    for d in chars:
        check_character(d, prefix=f"E7·{d.name}")


def check_structure(root):
    """整体结构：模块齐全、只经消息清单说话、不越界调用、各模块有测试且全部通过。"""
    sec = "整体结构"
    C = CONVENTIONS
    pkg = root / C["package"]
    mods, shared = C["modules"], C["shared"]

    missing = [m for m in mods + shared if not (pkg / m).exists() and not (pkg / f"{m}.py").exists()]
    add("S1", sec, "FAIL" if missing else "PASS",
        "六个模块和公共部分齐全" if not missing else f"缺少模块文件夹（{C['package']}/ 下）：" + "、".join(missing))

    cf = root / C["contract_file"]
    events = {}
    if not cf.exists():
        add("S2", sec, "FAIL", f"缺少消息清单（契约文件）{C['contract_file']}")
    else:
        try:
            events = json.loads(read_text(cf))
            bad = [k for k, v in events.items() if not isinstance(v, dict) or "fields" not in v]
            add("S2", sec, "FAIL" if bad or not events else "PASS",
                f"消息清单共 {len(events)} 种消息，每种都写明了内容字段" if not bad and events
                else "消息清单为空，或这些消息没写字段：" + "、".join(bad))
        except Exception as e:
            add("S2", sec, "FAIL", f"消息清单不是合法 JSON：{e}")

    # S3：模块之间不许直接 import 对方（只能用 bus 和 contracts）
    rx = re.compile(r"^\s*(?:from|import)\s+(?:%s\.|\.\.)(\w+)" % re.escape(C["package"]))
    cross = []
    for m in mods:
        mdir = pkg / m
        files = list(mdir.rglob("*.py")) if mdir.is_dir() else ([pkg / f"{m}.py"] if (pkg / f"{m}.py").exists() else [])
        for f in files:
            for i, line in enumerate(read_text(f).splitlines(), 1):
                mm = rx.match(line)
                if mm and mm.group(1) != m and mm.group(1) not in shared:
                    cross.append(f"{f.relative_to(root)}:{i}: {line.strip()}")
    add("S3", sec, "FAIL" if cross else "PASS",
        ("模块越界直接调用别的模块（只能经 bus / contracts）" + fmt_hits(cross)) if cross else "模块之间没有越界直接调用")

    # S4：代码里发出、订阅的消息名，必须都在消息清单里
    used = set()
    erx = re.compile(r"\b(?:emit|publish|subscribe|on_event|send_event)\(\s*['\"]([\w.:-]+)['\"]")
    for f in pkg.rglob("*.py") if pkg.is_dir() else []:
        used.update(erx.findall(read_text(f)))
    unknown = sorted(used - set(events))
    unused = sorted(set(events) - used)
    add("S4", sec, "FAIL" if unknown else "PASS",
        ("代码里用了清单里没有的消息：" + "、".join(unknown)) if unknown else f"代码里用到的 {len(used)} 种消息都在清单里")
    if unused:
        add("S4b", sec, "WARN", "清单里有、代码里没人用的消息（确认是否多余）：" + "、".join(unused))

    # S5：每个模块都有自己的假输入测试
    tdir = root / C["tests_dir"]
    no_test = [m for m in mods if not list(tdir.glob(f"test_{m}*.py"))] if tdir.is_dir() else mods
    add("S5", sec, "FAIL" if no_test else "PASS",
        "每个模块都有自己的测试" if not no_test else "这些模块没有测试：" + "、".join(no_test))

    # S5b：朗读引擎只经一个口子（2026-12-12 换成 MOSS）：只有 speech/engine_moss.py 碰引擎代码；
    #      去掉的旧引擎（Kokoro、ZipVoice、sherpa-onnx）不许留在代码里当备用
    eng_hits, old_hits = [], []
    erx2 = re.compile(r"^\s*(?:from|import)\s+(?:moss_tts_nano_onnx|onnxruntime)\b")
    orx = re.compile(r"sherpa_onnx|kokoro_zh|kokoro_multi|ZIPVOICE|KOKORO_|zipvoice_ready")
    for f in pkg.rglob("*.py") if pkg.is_dir() else []:
        for i, line in enumerate(read_text(f).splitlines(), 1):
            if erx2.match(line) and f.name != "engine_moss.py":
                eng_hits.append(f"{f.relative_to(root)}:{i}: {line.strip()}")
            if orx.search(line):
                old_hits.append(f"{f.relative_to(root)}:{i}: {line.strip()}")
    add("S5b", sec, "FAIL" if eng_hits or old_hits else "PASS",
        ("朗读引擎越过 engine_moss 直接调用" + fmt_hits(eng_hits) if eng_hits else "") +
        ("代码里还留着去掉的旧引擎" + fmt_hits(old_hits) if old_hits else "") if (eng_hits or old_hits)
        else "朗读引擎只经 speech/engine_moss.py 一个口子；旧引擎（Kokoro、ZipVoice）已全部去掉")

    # S5c：拿掉控件前先藏起来（2026-12-12 用户：切语言后一堆小窗口乱弹）。setParent(None) 会让控件变成独立的顶层窗口，
    #      没先 hide() 就会被显示出来；以后谁写 setParent(None) 都要在同一行先 hide() 同一个控件。
    orphan = []
    prx = re.compile(r"(?<![\w.])(\w+)\.setParent\(None\)")
    for f in pkg.rglob("*.py") if pkg.is_dir() else []:
        for i, line in enumerate(read_text(f).splitlines(), 1):
            for m in prx.finditer(line):
                if f"{m.group(1)}.hide()" not in line[:m.start()]:
                    orphan.append(f"{f.relative_to(root)}:{i}: {line.strip()}")
    add("S5c", sec, "FAIL" if orphan else "PASS",
        "拿掉控件前没先 hide()，会弹出小窗口" + fmt_hits(orphan) if orphan else "拿掉的控件都先 hide() 了，不会变成乱弹的小窗口")

    # S5d：首次准备（2026-12-12 用户定：连接程序全自动）。firstrun 只用标准库和 i18n，别的模块不 import 它；
    #      两个启动脚本都先跑它再开桌宠；它下载的 runtime/ 不进仓库；连接小程序的锁定文件随项目带着
    fr_bad = []
    frdir = pkg / "firstrun"
    if not (frdir / "__init__.py").is_file():
        fr_bad.append("缺少 cuddlepuff/firstrun")
    else:
        for f in frdir.glob("*.py"):
            for i, line in enumerate(read_text(f).splitlines(), 1):
                mm = re.match(r"^\s*(?:from|import)\s+cuddlepuff\.(\w+)", line)
                if mm and mm.group(1) not in ("i18n", "firstrun"):
                    fr_bad.append(f"{f.relative_to(root)}:{i}: {line.strip()}")
        for f in pkg.rglob("*.py"):
            if frdir in f.parents:
                continue
            if re.search(r"^\s*(?:from|import)\s+cuddlepuff\.firstrun|from cuddlepuff import .*\bfirstrun\b", read_text(f), re.M):
                fr_bad.append(f"{f.relative_to(root)}：别的模块不许 import firstrun")
    for lname in (C["launcher_windows"], C["launcher_mac"]):
        lt = read_text(root / lname)
        if "cuddlepuff.firstrun" not in lt:
            fr_bad.append(f"{lname} 没先跑 python -m cuddlepuff.firstrun")
    if "runtime/" not in read_text(root / ".gitignore"):
        fr_bad.append(".gitignore 没写 runtime/（下载的 Node 不能进仓库）")
    for a in ("claude", "codex"):
        if not (root / "agents" / a / "package-lock.json").is_file():
            fr_bad.append(f"agents/{a}/package-lock.json 不在（首次准备要按它装）")
    add("S5d", sec, "FAIL" if fr_bad else "PASS",
        "首次准备的结构不对" + fmt_hits(fr_bad) if fr_bad else "首次准备：只经 firstrun 一个口子，启动脚本先跑它，下载的 Node 不进仓库，锁定文件都在")

    # S5e：导入形象（2026-12-12）只经 avatar 模块对外的 import_skin / list_characters；别的地方不直接 import skin_import；
    #      角色菜单从 avatar.list_characters 现列（导入的马上出现），不再直接用写死的 shell.CHARACTERS
    sk_bad = []
    for f in pkg.rglob("*.py"):
        if f.parent.name == "avatar":
            continue
        tx = read_text(f)
        if re.search(r"skin_import", tx):
            sk_bad.append(f"{f.relative_to(root)}：只能用 avatar.import_skin / avatar.list_characters")
    mt = read_text(pkg / "__main__.py")
    if "characters=shell.CHARACTERS" in mt or "avatar.list_characters(" not in mt:
        sk_bad.append("__main__.py：角色菜单要用 avatar.list_characters(shell.CHARACTERS)")
    add("S5e", sec, "FAIL" if sk_bad else "PASS",
        "导入形象的结构不对" + fmt_hits(sk_bad) if sk_bad else "导入形象只经 avatar 对外的口子；角色菜单现列，导入的形象马上出现")

    # S6：跑全部测试
    if tdir.is_dir() and list(tdir.glob("test_*.py")):
        import subprocess
        try:
            r = subprocess.run([sys.executable, "-m", "pytest", "-q", str(tdir)], cwd=root,
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=600)
            tail = ((r.stdout or "") + (r.stderr or "")).strip().splitlines()[-3:]   # 测试输出里有中文：按 UTF-8 读
            if "No module named pytest" in r.stderr:
                add("S6", sec, "FAIL", "没装 pytest，测试跑不了：pip install pytest")
            else:
                add("S6", sec, "PASS" if r.returncode == 0 else "FAIL",
                    ("全部测试通过：" if r.returncode == 0 else "有测试没通过：") + " / ".join(tail))
        except Exception as e:
            add("S6", sec, "FAIL", f"测试跑不起来：{e}")
    else:
        add("S6", sec, "FAIL", "没有任何测试可跑")


UI_CALLS = {"setText", "setWindowTitle", "setToolTip", "setPlaceholderText", "addMenu", "addAction", "addItem",
            "addRow", "QLabel", "QPushButton", "QCheckBox", "QAction", "drawText", "showMessage", "insertItem"}
UI_LITERAL_OK = {"Cuddlepuff"}          # 品牌名不翻译


def _literal_texts(tree):
    """代码里的字符串常量（不含文档字符串），返回 [(行号, 文字)]。"""
    import ast
    docs = set()
    for n in ast.walk(tree):
        if isinstance(n, (ast.Module, ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)) and n.body \
                and isinstance(n.body[0], ast.Expr) and isinstance(getattr(n.body[0], "value", None), ast.Constant):
            docs.add(id(n.body[0].value))
    return [(n.lineno, n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def check_i18n(root):
    """多语言：界面文字只许放在语言文件里；代码用到的键英文底里都要有；各语言的占位符一致。"""
    import ast, string
    sec = "多语言"
    pkg = root / CONVENTIONS["package"]
    idir = root / CONVENTIONS["i18n_dir"]
    cjk = re.compile(r"[぀-ヿ㐀-鿿가-힯＀-￯]")
    hard, ui_lit, used, no_live = [], [], set(), []
    for p in pkg.rglob("*.py"):
        if idir in p.parents or "__pycache__" in p.parts:
            continue
        rel = p.relative_to(root)
        try:
            tree = ast.parse(read_text(p))
        except SyntaxError as e:
            hard.append(f"{rel}: 语法错误 {e}"); continue
        src_lines = read_text(p).splitlines()
        ui_t_calls = 0
        for ln, txt in _literal_texts(tree):
            if cjk.search(txt) and "i18n-ok" not in src_lines[ln - 1]:   # 行尾标 i18n-ok：不是界面文字的数据（须写明理由）
                hard.append(f"{rel}:{ln} {txt[:40]!r}")
        for n in ast.walk(tree):
            if not isinstance(n, ast.Call):
                continue
            fn = n.func.attr if isinstance(n.func, ast.Attribute) else getattr(n.func, "id", "")
            if fn == "t" and n.args and isinstance(n.args[0], ast.Constant) and isinstance(n.args[0].value, str):
                used.add(n.args[0].value)
            if fn in UI_CALLS and n.args and isinstance(n.args[0], ast.Call) \
                    and getattr(n.args[0].func, "id", "") == "t":
                ui_t_calls += 1
            if fn in UI_CALLS:
                for a in n.args[:1]:
                    if isinstance(a, ast.Constant) and isinstance(a.value, str) and a.value not in UI_LITERAL_OK \
                            and any(ch.isalpha() for ch in a.value):
                        ui_lit.append(f"{rel}:{n.lineno} {fn}({a.value[:30]!r})")
        src = read_text(p)
        if ui_t_calls and "ui.language_changed" not in src and "i18n-fresh" not in src:
            no_live.append(f"{rel}（{ui_t_calls} 处界面文字，没听 ui.language_changed）")
    add("I5", sec, "FAIL" if no_live else "PASS",
        "换界面语言当场生效：用 t() 给界面控件写字的模块都要听 ui.language_changed（每次新建的窗口在函数行尾标 i18n-fresh）"
        + ("：\n" + fmt_hits(no_live) if no_live else ""))
    add("I1", sec, "FAIL" if hard else "PASS",
        "代码里不许直接写中日韩界面文字（注释和文档字符串除外），要放进语言文件" + ("：\n" + fmt_hits(hard) if hard else ""))
    add("I2", sec, "FAIL" if ui_lit else "PASS",
        "界面控件的文字必须用 t(\"键\") 取，不许写死" + ("：\n" + fmt_hits(ui_lit) if ui_lit else ""))
    files = sorted((idir / "locales").glob("*.json")) if (idir / "locales").exists() else []
    tables = {}
    for f in files:
        try:
            tables[f.stem] = json.loads(read_text(f))
        except ValueError as e:
            add("I3", sec, "FAIL", f"语言文件不是合法 JSON：{f.name} {e}")
    base = tables.get("en")
    if base is None:
        add("I3", sec, "FAIL", "缺英文底 cuddlepuff/i18n/locales/en.json"); return
    missing = sorted(k for k in used if k not in base)
    add("I3", sec, "FAIL" if missing else "PASS",
        f"代码里用到的 {len(used)} 个文字键都在英文底里" if not missing else "英文底里缺这些键：" + "、".join(missing))
    fields = lambda s: sorted({f for _, f, _, _ in string.Formatter().parse(s) if f})
    bad, gaps = [], []
    for code, tab in tables.items():
        if code == "en":
            continue
        for k, v in tab.items():
            if k in base and fields(v) != fields(base[k]):
                bad.append(f"{code}.{k}: {fields(v)} ≠ en {fields(base[k])}")
        gaps += [f"{code}.{k}" for k in base if k not in tab]
    add("I4", sec, "FAIL" if bad else "PASS",
        f"各语言（{', '.join(sorted(tables))}）的占位符和英文一致" if not bad else "占位符和英文不一致：\n" + fmt_hits(bad))
    if gaps:
        add("I4b", sec, "WARN", "这些键没翻译，会显示英文：" + "、".join(gaps[:20]))


def copied_lines(root, other, min_run=6):
    """找出与对方源码连续 min_run 行以上完全相同的片段（忽略空行和很短的行）。"""
    def norm_lines(t):
        return [l.strip() for l in t.splitlines() if len(l.strip()) > 12]
    theirs = set()
    for p in walk_files(other):
        if p.suffix.lower() in (".js", ".py", ".html", ".css"):
            ls = norm_lines(read_text(p))
            for i in range(len(ls) - min_run + 1):
                theirs.add(hash(tuple(ls[i:i + min_run])))
    hits = []
    for p in walk_files(root):
        if p.suffix.lower() in (".js", ".py", ".html", ".css") and not is_vendor(p, root):
            ls = norm_lines(read_text(p))
            for i in range(len(ls) - min_run + 1):
                if hash(tuple(ls[i:i + min_run])) in theirs:
                    hits.append(f"{p.relative_to(root)}: 「{ls[i][:60]}」起连续 {min_run} 行相同")
                    break
    return hits


# ---------------------------------------------------------------------------
# 角色文件检查（现在就能用：拿 RunningHub 拆出来的 PSD 测）
# ---------------------------------------------------------------------------
def base_name(n):
    n = n.strip().lower()
    n = re.sub(r"[ _-](l|r)$", "", n)
    if n != "eye_close2":
        n = re.sub(r"_\d+$", "", n)
    return n


def check_eggs(edir, prefix):
    """视频彩蛋：透明背景、没有声音、首尾帧和 2.5D 待机姿势一致（切换不跳）。"""
    import shutil, subprocess
    sec = "形象与换皮·视频彩蛋"
    vids = sorted(edir.glob("*.webm"))
    others = [f.name for f in edir.iterdir() if f.suffix.lower() in (".mp4", ".mov", ".gif", ".avi")]
    if others:
        add(prefix + "-E0", sec, "FAIL", "彩蛋必须是透明背景的 .webm，这些格式不行：" + "、".join(others))
    if not vids:
        add(prefix + "-E1", sec, "WARN", f"{edir} 下没有 .webm 彩蛋")
        return
    if not shutil.which("ffprobe") or not shutil.which("ffmpeg"):
        add(prefix + "-E1", sec, "FAIL", "需要 ffmpeg / ffprobe 才能检查彩蛋视频")
        return
    idle = edir / "idle.png"
    if not idle.exists():
        add(prefix + "-E2", sec, "FAIL", "缺少 idle.png（2.5D 待机姿势截图），没法核对首尾帧")
    for v in vids:
        info = json.loads(subprocess.run(["ffprobe", "-v", "error", "-show_streams", "-of", "json", str(v)],
                                         capture_output=True, text=True).stdout or "{}")
        streams = info.get("streams", [])
        audio = [x for x in streams if x.get("codec_type") == "audio"]
        vs = [x for x in streams if x.get("codec_type") == "video"]
        alpha = any("a" in (x.get("pix_fmt") or "")[3:5] or str((x.get("tags") or {}).get("alpha_mode", (x.get("tags") or {}).get("ALPHA_MODE", ""))) == "1" for x in vs)
        add(prefix + "-E3", sec, "FAIL" if audio else "PASS", f"{v.name}：" + ("带了声音，彩蛋不要声音和音乐" if audio else "没有声音"))
        add(prefix + "-E4", sec, "PASS" if alpha else "FAIL", f"{v.name}：" + ("背景透明" if alpha else "没有透明通道，背景没抠掉"))
        if idle.exists():
            try:
                import numpy as np
                from PIL import Image
                ref = Image.open(idle).convert("RGBA")
                diffs = []
                for pos in (["-ss", "0"], ["-sseof", "-0.05"]):
                    r = subprocess.run(["ffmpeg", "-v", "error", "-c:v", "libvpx-vp9", *pos, "-i", str(v), "-frames:v", "1",
                                        "-f", "image2pipe", "-vcodec", "png", "-"], capture_output=True)
                    import io
                    fr = Image.open(io.BytesIO(r.stdout)).convert("RGBA").resize(ref.size)
                    a, b = np.asarray(ref).astype(float), np.asarray(fr).astype(float)
                    diffs.append(float(np.abs(a - b).mean()))
                ok = max(diffs) <= 12
                add(prefix + "-E5", sec, "PASS" if ok else "FAIL",
                    f"{v.name}：首帧差 {diffs[0]:.1f}、尾帧差 {diffs[1]:.1f}（≤12 算和待机姿势一致）" + ("" if ok else "，切换时会跳"))
            except Exception as e:
                add(prefix + "-E5", sec, "FAIL", f"{v.name}：没法比对首尾帧（{e}）")


def check_character(path, prefix="F"):
    sec = "形象与换皮·角色文件"
    path = Path(path)
    if path.is_dir():
        psds = sorted(path.glob("*.psd"))
        psds = [p for p in psds if "depth" not in p.name.lower()] or psds
        jsons = sorted(j for j in path.glob("*.json") if j.name != "display.json")   # display.json 是我们自己的显示大小设置，不是引擎参数
        disp = path / "display.json"
        if disp.exists():
            try:
                dd = json.loads(read_text(disp))
                ok = isinstance(dd, dict) and set(dd) <= {"scale", "feet_y", "shift_y", "arm_l", "arm_r", "mid_x", "arm_l_rest", "arm_r_rest", "hands_over_body"} and 0.5 <= float(dd.get("scale", 1)) <= 2.5
            except (ValueError, TypeError):
                ok = False
            add(prefix + "-2b", sec, "PASS" if ok else "FAIL",
                f"{path.name}：display.json（显示大小）" + ("格式正确" if ok else "格式不对：只能有 scale(0.5–2.5)、feet_y、shift_y、arm_l、arm_r、mid_x"))
        if not psds:
            add(prefix + "-1", sec, "FAIL", f"{path}：没有分层 PSD")
            return
        psd = psds[0]
        add(prefix + "-2", sec, "PASS" if jsons else "FAIL",
            f"{path.name}：参数文件（每层深度、眨眼、呼吸、头发物理）" + ("存在" if jsons else "缺少"))
        for j in jsons:
            try:
                d = json.loads(read_text(j))
                ok = isinstance(d, dict) and "params" in d and "layers" in d
                add(prefix + "-3", sec, "PASS" if ok else "FAIL",
                    f"{j.name}：" + ("是 Anime2.5DRig 参数格式（含 params、layers）" if ok else "不是 Anime2.5DRig 参数格式"))
            except Exception as e:
                add(prefix + "-3", sec, "FAIL", f"{j.name}：JSON 读不了（{e}）")
    else:
        psd = path
    try:
        from psd_tools import PSDImage
    except ImportError:
        add(prefix + "-4", sec, "FAIL", "缺少 psd-tools，无法检查图层：pip install psd-tools")
        return
    try:
        p = PSDImage.open(psd)
    except Exception as e:
        add(prefix + "-4", sec, "FAIL", f"{psd.name}：PSD 打不开（{e}）")
        return
    layers = [l for l in p.descendants() if l.kind != "group"]
    names = [l.name for l in layers]
    bases = {base_name(n) for n in names}
    unknown = sorted({n for n in names if base_name(n) not in SEETHROUGH_LAYERS})
    add(prefix + "-4", sec, "PASS" if len(layers) >= 8 else "FAIL",
        f"{psd.name}：{p.width}×{p.height}，{len(layers)} 层")
    add(prefix + "-5", sec, "PASS" if not unknown else "WARN",
        "图层名都是 See-through 命名" if not unknown else "这些图层名引擎不认识，会当普通层处理：" + "、".join(unknown))
    # Anime2.5DRig 只认一整层（如 eyewhite），自己按脸中线分左右；See-through 节点输出的 -l/-r、_l/_r 分开层它不认，眨眼会失效
    sided = sorted({n for n in names if re.search(r"[ _-](l|r)$", n.strip().lower())})
    add(prefix + "-5b", sec, "PASS" if not sided else "FAIL",
        "没有左右分开的图层" if not sided else "这些层左右分开了，引擎不认（眼睛不会眨）：" + "、".join(sided) + "；要把左右两层合成一层")
    missing = [label for label, opts in REQUIRED_LAYERS if not any(o in bases for o in opts)]
    cname6 = path.name if path.is_dir() else path.parent.name
    allowed = CONVENTIONS["approved_exceptions"].get(cname6, {}).get("F-6", [])
    excused = [m for m in missing if m in allowed]
    missing = [m for m in missing if m not in allowed]
    add(prefix + "-6", sec, "PASS" if not missing else "FAIL",
        ("核心层齐全（脸、前发、后发、眼白、瞳孔、睫毛、眉毛、嘴）" if not missing else "缺核心层：" + "、".join(missing))
        + ("；已批准例外（不要求）：" + "、".join(excused) if excused else ""))
    empty = [l.name for l in layers if l.bbox == (0, 0, 0, 0) or l.width == 0]
    add(prefix + "-7", sec, "PASS" if not empty else "FAIL", "没有空图层" if not empty else "空图层：" + "、".join(empty))
    # 大纲·所有角色统一要求：以浅色为主，深色桌面上也看得见
    try:
        import numpy as np
        im = np.asarray(p.composite(force=True).convert("RGBA")).astype(float)  # 按图层重新合成，PSD 自带的合成图背景是不透明黑色
        solid = im[..., 3] > 128
        lum = 0.299 * im[..., 0] + 0.587 * im[..., 1] + 0.114 * im[..., 2]
        dark = float(((lum < 70) & solid).sum()) / max(1, int(solid.sum()))
        cname = path.name if path.is_dir() else path.parent.name
        why = CONVENTIONS["approved_exceptions"].get(cname, {}).get("F-9")
        if dark <= 0.30:
            add(prefix + "-9", sec, "PASS", f"以浅色为主：深色部分占角色面积 {dark:.0%}")
        elif why:
            add(prefix + "-9", sec, "PASS", f"深色部分占角色面积 {dark:.0%}，超过 30%，已批准例外（{why}）")
        else:
            add(prefix + "-9", sec, "WARN", f"以浅色为主：深色部分占角色面积 {dark:.0%}，超过 30%，放在深色桌面上可能看不清")
    except Exception as e:
        add(prefix + "-9", sec, "WARN", f"没能统计颜色深浅（{e}）")
    add(prefix + "-10", "形象与换皮·角色文件", "INFO", "细深色描边：请在人工验收时对着深色和浅色壁纸各看一眼")
    if Path(path).is_dir() and (Path(path) / CONVENTIONS["eggs_dir"]).is_dir():
        check_eggs(Path(path) / CONVENTIONS["eggs_dir"], prefix)
    opt = [n for n in ("eye_close", "mouth_open", "mouth_close") if n not in bases]
    if opt:
        add(prefix + "-8", sec, "INFO", "没有 " + "、".join(opt) + " 层，引擎会自动补通用的（效果略差，可接受）")


# ---------------------------------------------------------------------------
# 人工验收表（程序查不了，必须实际操作）
# ---------------------------------------------------------------------------
MANUAL = [
    ("定位", "M01", "普通电脑（集显 / AMD）上能流畅运行，不接本地模型时几乎不占显卡"),
    ("形象与换皮", "M02", "桌面上只显示形象：透明、无边框、永远置顶；可拖到任意位置"),
    ("形象与换皮", "M03", "托盘图标右键有：设置、换皮、退出"),
    ("形象与换皮", "M04", "底层自动动作：呼吸、头发摆动、随机眨眼、头跟着鼠标转"),
    ("形象与换皮", "M05", "表演层四部分都在动：头眼眉嘴、身体（跳、压扁拉伸、倾斜）、四肢（大臂小臂、大腿小腿绕关节转）、特效小图标"),
    ("形象与换皮", "M06", "每个状态有几套动作随机播放：干活（挠头冒齿轮）、完成（欢呼跳起）、待机（跳舞冒音符）等，连看几次不完全重复"),
    ("形象与换皮", "M07", "自带角色打开就能用；导入 RunningHub 拆出来的 PSD 压缩包后原样能动"),
    ("形象与换皮", "M08", "完成提醒的语音可以换成自己的"),
    ("形象与换皮", "M08b", "视频彩蛋只偶尔出现（连续用一小时，同一个彩蛋不会频繁重复）；切进切出看不出跳动；画风和 Q 版角色一致"),
    ("大脑接入方式", "M09", "本地模型：填本机地址（如 Strata-T8）能问答"),
    ("大脑接入方式", "M10", "API 密钥：填自己的地址和密钥能问答"),
    ("大脑接入方式", "M11", "命令行：填 Claude Code（-p）、Codex 或其他命令行智能体的调用命令都能用；后台运行，不弹任何窗口"),
    ("ComfyUI 陪跑功能", "M12", "ComfyUI 跑任务时头顶有进度条，进度跟实际一致"),
    ("ComfyUI 陪跑功能", "M13", "跑完语音播报一声"),
    ("ComfyUI 陪跑功能", "M14", "报错时自动截取错误信息和日志末尾，交给大脑，用大白话说出原因"),
    ("ComfyUI 陪跑功能", "M15", "拖图片到身上，说“反推提示词”，能返回提示词"),
    ("ComfyUI 陪跑功能", "M16", "框选就能问：按快捷键框一块屏幕，可打问题也可直接回车，回答在气泡里；不按快捷键时绝不截屏"),
    ("结果怎么交回给用户", "M17", "短结果：头上冒气泡，可念出来，有复制按钮"),
    ("结果怎么交回给用户", "M18", "长结果：点气泡展开成旁边小面板，能收起"),
    ("结果怎么交回给用户", "M19", "文件结果：存到输出文件夹，举出带缩略图或文件名的小卡片，点一下打开或定位文件夹；干活时扛进度条，做完喊人"),
    ("权限与对话", "M20", "命令行要“允许”时，小宠物冒气泡问，点一下才继续；权限和用户在 Claude Code 里配的一致，不多不少"),
    ("权限与对话", "M21", "能接着上一轮会话聊"),
    ("运行与安装形式", "M22", "Windows：解压后第一次双击自动建环境并建桌面快捷方式；第二次起点图标直接开，不再装环境"),
    ("运行与安装形式", "M23", "皮肤包可以单独导入"),
    ("合规边界", "M24", "README 和教程只演示各接口的正常调用；发布前按当时各家最新条款再核对一遍"),
]


def write_report(out_path, target):
    fails = [r for r in results if r[2] == "FAIL"]
    warns = [r for r in results if r[2] == "WARN"]
    lines = ["# Cuddlepuff 质检报告", "", f"检查对象：`{target}`", "",
             f"自动检查：{len(results)} 项，FAIL {len(fails)}，WARN {len(warns)}", "",
             "结论：" + ("**不合格**，FAIL 项必须修好后重跑" if fails else ("自动检查通过，WARN 项需人工确认" if warns else "自动检查全部通过")),
             "", "## 自动检查", "", "| 编号 | 大纲章节 | 结果 | 说明 |", "|---|---|---|---|"]
    for cid, sec, lvl, msg in results:
        lines.append(f"| {cid} | {sec} | {lvl} | {msg.replace(chr(10), '<br>').replace('|', '／')} |")
    lines += ["", "## 人工验收表（逐条实际操作，填“通过 / 不通过”）", "",
              "| 编号 | 大纲章节 | 验收内容 | 结果 | 备注 |", "|---|---|---|---|---|"]
    for sec, cid, text in MANUAL:
        lines.append(f"| {cid} | {sec} | {text} |  |  |")
    Path(out_path).write_text("\n".join(lines) + "\n", encoding="utf-8")
    return fails, warns


def main():
    ap = argparse.ArgumentParser(description="Cuddlepuff 质检（依据大纲）")
    ap.add_argument("project", nargs="?", help="项目文件夹")
    ap.add_argument("--character", help="单独检查一个角色 PSD 或角色文件夹")
    ap.add_argument("--forbid", help="小肥猴源码文件夹，用于逐行比对有没有抄代码")
    a = ap.parse_args()
    if not a.project and not a.character:
        ap.error("至少给一个项目文件夹或 --character")
    if a.project:
        root = Path(a.project).resolve()
        if not root.is_dir():
            sys.exit(f"项目文件夹不存在：{root}")
        check_project(root, a.forbid)
    if a.character:
        check_character(Path(a.character).resolve())
    out = (Path(a.project) / "qc_report.md") if a.project else Path("qc_report.md")
    fails, warns = write_report(out, a.project or a.character)
    for cid, sec, lvl, msg in results:
        print(f"[{lvl:4}] {cid:<10} {sec}｜{msg}")
    print(f"\n报告：{out.resolve()}")
    print(f"FAIL {len(fails)}，WARN {len(warns)}；人工验收 {len(MANUAL)} 条待填")
    sys.exit(1 if fails else 0)


if __name__ == "__main__":
    main()
