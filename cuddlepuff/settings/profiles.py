"""连接档案：每一家 AI 小伙伴一张卡片（Claude、Codex、Grok…），卡片里用滑杆在“本机命令行”和“API”之间切换，
两边的设置各存各的，切过去就直接用。本地模型和没有命令行的家只有 API 一边。
密钥不写进设置文件：勾了“记住密钥”存进系统的加密保管处（Windows 凭据管理器，经 keyring），
不勾只放在这次运行的内存里，关掉桌宠就没了（适合公司或公用电脑）。"""
import uuid
from pathlib import Path
from cuddlepuff.i18n import t

SERVICE = "Cuddlepuff"
_memory_keys = {}          # 不记住的密钥：只在本次运行内存里

# 各家：命令行（调用命令、续接参数追加在后面、或续接命令整条替换）和 API（OpenAI 兼容地址）。
# 全部来自各家官方文档（2026-12-11 核对，见 HANDOFF）。{prompt} 处换成问题。cli 为空 = 没有命令行。
# 每家可带 "model"：卡片“模型”留空时用的推荐模型（2026-12-12 按官方文档）；没写的家留空时问它的模型清单自动挑。
PROVIDERS = {
    "claude_code": {"name": "Claude", "cli": {"exe": "claude", "cli_command": "claude -p {prompt}", "cli_continue": "--continue", "cli_continue_command": ""},
                    "api": "https://api.anthropic.com/v1", "model": "claude-sonnet-5-5"},
    "codex":       {"name": "Codex", "cli": {"exe": "codex", "cli_command": "codex exec --skip-git-repo-check {prompt}", "cli_continue": "",
                                             "cli_continue_command": "codex exec resume --last --skip-git-repo-check {prompt}"},
                    "api": "https://api.openai.com/v1", "model": "gpt-6.2-sol"},          # Codex 要求在 Git 仓库里跑，--skip-git-repo-check 跳过（用户实测可用）
    "grok":        {"name": "Grok", "cli": {"exe": "grok", "cli_command": "grok -p {prompt}", "cli_continue": "--continue", "cli_continue_command": ""},
                    "api": "https://api.x.ai/v1", "model": "grok-4.7"},
    # Gemini：2026-12-12 曾只留 API（谷歌常见问题说个人订阅不支持被第三方程序包着用）；2026-12-15 用户定：
    # 桌宠只是接入的壳，命令行、API 两边都摆上，用哪种由用户自己决定（风险写在使用协议里）。
    # 命令行＝Google 官方的 Antigravity CLI（agy，替代旧 Gemini CLI）；它自带 ACP 模式“agy acp”（官方文档 antigravity.google/docs/cli/acp）。
    # 新建卡片默认 API（多数人没装 agy；谷歌也建议第三方软件用 API 密钥），装了的自己拨到命令行。
    "gemini":      {"name": "Gemini", "cli": {"exe": "agy", "cli_command": "agy -p {prompt}", "cli_continue": "", "cli_continue_command": ""},
                    "api": "https://generativelanguage.googleapis.com/v1beta/openai/", "model": "gemini-3.8-flash",
                    "default_mode": "api"},
    "qwen":        {"name": "Qwen", "cli": {"exe": "qwen", "cli_command": "qwen -p {prompt}", "cli_continue": "--continue", "cli_continue_command": ""},
                    "api": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1"},
    "kimi":        {"name": "Kimi", "cli": {"exe": "kimi", "cli_command": "kimi -p {prompt}", "cli_continue": "--continue", "cli_continue_command": ""},
                    "api": "https://api.moonshot.ai/v1"},
    # 国内几家：没有官方命令行工具，只有 API；地址用中国大陆的官方地址（2026-12-11 按各家文档核对）
    "deepseek":    {"name": "DeepSeek", "cli": None, "api": "https://api.deepseek.com/v1"},
    "doubao":      {"name": "", "cli": None, "api": "https://ark.cn-beijing.volces.com/api/v3"},     # 火山方舟（豆包）
    "glm":         {"name": "", "cli": None, "api": "https://open.bigmodel.cn/api/paas/v4/"},       # 智谱
    "minimax":     {"name": "MiniMax", "cli": None, "api": "https://api.minimaxi.com/v1"},
    # 其他个人常用的（2026-12-11 核对）：Mistral（法国，有命令行 Vibe）、OpenRouter（一把密钥用几百个模型）、Groq；本机的 Ollama、LM Studio
    "mistral":     {"name": "Mistral", "cli": {"exe": "vibe", "cli_command": "vibe --prompt {prompt}", "cli_continue": "--continue", "cli_continue_command": ""},
                    "api": "https://api.mistral.ai/v1"},
    "openrouter":  {"name": "OpenRouter", "cli": None, "api": "https://openrouter.ai/api/v1"},
    "groq":        {"name": "Groq", "cli": None, "api": "https://api.groq.com/openai/v1"},
    "ollama":      {"name": "Ollama", "cli": None, "api": "http://localhost:11434/v1"},
    "lmstudio":    {"name": "LM Studio", "cli": None, "api": "http://localhost:1234/v1"},
    # 俄罗斯：Yandex AI Studio（YandexGPT），OpenAI 兼容，另要“目录 ID”（folder ID，请求头 OpenAI-Project），模型写成 gpt://<目录ID>/yandexgpt/latest
    "yandex":      {"name": "", "cli": None, "api": "https://ai.api.cloud.yandex.net/v1", "project": True},
    # 本地模型（如 Strata）。API 一边只能聊文字；本机一边 = 给它套上 DeepSeek Harness 这层“壳”（2026-12-15 用户定：
    # 就用原来这张本地模型卡，不另加卡），壳负责读文件、看图、动手，思考的还是本地模型（Harness 设置里选的那个）。
    # 平常走 ACP（见 ACP_HARNESS）；这里的命令行只是关掉“实时显示”时的备用（一问一答）。
    "local":       {"name": "", "cli": {"exe": "dsh", "cli_command": "dsh --profile headless {prompt}", "cli_continue": "", "cli_continue_command": ""},
                    "api": "http://127.0.0.1:8000/v1"},
    "custom":      {"name": "", "cli": {"exe": "", "cli_command": "", "cli_continue": "", "cli_continue_command": ""}, "api": ""},
}
# 有国际版和国内版两个地址的几家：设置里 API 一边多一个“国际版 | 国内版”滑杆，滑到哪边就用哪边的官方地址。
# 第一个是默认。（2026-12-11 按各家文档核对）
REGIONS = {
    "qwen":    {"intl": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1", "cn": "https://dashscope.aliyuncs.com/compatible-mode/v1"},
    "kimi":    {"intl": "https://api.moonshot.ai/v1", "cn": "https://api.moonshot.cn/v1"},
    "minimax": {"cn": "https://api.minimaxi.com/v1", "intl": "https://api.minimax.io/v1"},
    "glm":     {"cn": "https://open.bigmodel.cn/api/paas/v4/", "intl": "https://api.z.ai/api/paas/v4/"},          # 国际版叫 Z.ai
    "doubao":  {"cn": "https://ark.cn-beijing.volces.com/api/v3", "intl": "https://ark.ap-southeast.bytepluses.com/api/v3"},  # 国际版是 BytePlus ModelArk
}


def region_of(profile):
    """这张卡现在用的是国际版还是国内版；没有两个地址的家返回空。"""
    regs = REGIONS.get(profile.get("provider"))
    if not regs:
        return ""
    if profile.get("region") in regs:
        return profile["region"]
    for r, url in regs.items():
        if profile.get("base_url") == url:
            return r
    return next(iter(regs))


def set_region(profile, region):
    """滑到国际版或国内版：地址换成那一边的官方地址。"""
    regs = REGIONS.get(profile.get("provider"))
    if regs and region in regs:
        profile["region"] = region
        profile["base_url"] = regs[region]
    return profile


ORDER = ["claude_code", "codex", "grok", "gemini", "qwen", "kimi", "deepseek", "doubao", "glm", "minimax", "mistral", "yandex", "openrouter", "groq", "ollama", "lmstudio", "local", "custom"]
# 命令行那一边能走 ACP（新连接方式）的家：程序后面接这些参数就进入 ACP 模式。走 ACP 才有授权弹窗（允许 / 拒绝）。
# grok 2026-12-11 实测 1.0.106；gemini --acp、qwen --acp、kimi acp 按各家官方文档（2026-12-11 查，用户电脑上没装，未实测）
ACP_ARGS = {"grok": "agent stdio", "qwen": "--acp", "kimi": "acp", "gemini": "acp"}   # gemini＝agy acp（2026-12-15 加回，官方文档）
# ACP 模式是另一个程序的家：和命令行程序装在一起（Mistral Vibe 另带 vibe-acp，按官方说明，未实测）
ACP_CLI_EXE = {"mistral": "vibe-acp"}
# 命令行一边要靠官方连接小程序的家（装在 agents/<名字>/ 下），小程序去调用户自己装的命令行程序、用它自己的登录，桌宠不碰登录。
# Codex：@agentclientprotocol/codex-acp 2.14.0（Apache-2.0）；装的时候不要它顺带的 490 MB Codex（--omit=optional），
# 经 CODEX_PATH 用用户自己的 codex（2026-12-11 用户的是 0.177）。
# 权限模式（用户 2026-12-11 定：工作区模式）：在工作文件夹里随便干活，往外写文件、联网先弹窗问用户。
# codex-acp 默认的 “agent”（自动审核）会让 Codex 自己的审核员替用户批准，实测往外写文件没问就做了，所以不用。
# 档案里的 agent_mode 可以改（read-only / workspace-write / agent / agent-full-access），不写就用工作区模式。
ACP_CLI_HELPER = {"codex": {"dir": "codex", "entry": "node_modules/@agentclientprotocol/codex-acp/dist/index.js",
                            "path_env": "CODEX_PATH", "mode_env": "INITIAL_AGENT_MODE", "mode_default": "workspace-write"}}
# 本机一边借“桌面版自带命令行”当壳的卡：本地模型卡借 DeepSeek Harness（Electron 程序，dsh.cmd 只是用 ELECTRON_RUN_AS_NODE 跑它里面的 cli.js）。
# 桌宠不经 dsh.cmd，直接起那个 exe：停止时杀的就是它本身，不会留下没人管的子进程（2026-12-15 实测 headless 空转时 cmd 杀不干净）。
# “--profile acp”是它的 ACP 模式；“--patch 用户桌面版的设置”让它用用户在 Harness 设置里选的模型（如本地 Strata），桌宠不另设模型。
ACP_HARNESS = {"local": {"bin": ("resources", "runtime", "cli", "bin", "dsh.cmd"), "exe": "DeepSeek Harness.exe",
                            "cli_js": ("resources", "app.asar", "dsh", "node_modules", "@deepseek-ai", "dsh-desktop-host", "lib", "cli.js"),
                            "home_env": "DSH_HOME", "home": ".dsh", "patch": ("profiles", "desktop", "cordis.patch.yml"),
                            "app_names": ("DeepSeek Harness", "deepseekharness", "DeepSeekHarness")}}


def harness_root(pid, cmd=""):
    """这家桌面版的安装文件夹：先看命令里写的程序（dsh.cmd 在安装文件夹下 resources\\runtime\\cli\\bin），再在常见位置找。找不到返回 None。"""
    import os, string
    h = ACP_HARNESS.get(pid)
    if not h:
        return None
    prog = program_of(cmd) if cmd else ""
    if prog and Path(prog).name.lower() == h["bin"][-1]:
        root = Path(prog).resolve().parents[len(h["bin"]) - 1]
        if (root / h["exe"]).is_file():
            return root
    cands = []
    for base in (os.environ.get("LOCALAPPDATA"), os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)")):
        if base:
            cands += [Path(base) / "Programs" / n for n in h["app_names"]] + [Path(base) / n for n in h["app_names"]]
    if os.name == "nt":                              # 装在某个盘根目录下（如 E:\deepseekharness）
        cands += [Path(f"{d}:\\") / n for d in string.ascii_uppercase if Path(f"{d}:\\").exists() for n in h["app_names"]]
    for c in cands:
        if (c / h["exe"]).is_file():
            return c
    return None


def harness_patch(pid):
    """用户桌面版的设置文件（其中有用户在 Harness 里选的模型）；没有返回 None。"""
    import os
    h = ACP_HARNESS[pid]
    home = Path(os.environ.get(h["home_env"]) or (Path.home() / h["home"]))
    f = home.joinpath(*h["patch"])
    return f if f.is_file() else None


def harness_model(pid):
    """用户在桌面版设置里选的模型（它的 ACP 模式开会话时不看这一项，默认用 DeepSeek 官方，2026-12-15 实测），
    换成 ACP 会话“模型”选项的值：'["提供方","模型"]'。读不到返回空。"""
    import json, re
    f = harness_patch(pid) if pid in ACP_HARNESS else None
    if f is None:
        return ""
    try:
        txt = f.read_text(encoding="utf-8")
    except OSError:
        return ""
    m = re.search(r"^- id:\s*agent-default-model\s*$(.*?)(?=^- id:|\Z)", txt, re.M | re.S)
    if not m:
        return ""
    prov = re.search(r"^\s+provider:\s*['\"]?([^'\"\s]+)", m.group(1), re.M)
    model = re.search(r"^\s+model:\s*['\"]?([^'\"\s]+)", m.group(1), re.M)
    return json.dumps([prov.group(1), model.group(1)], separators=(",", ":")) if prov and model else ""


def acp_options(profile):
    """开 ACP 会话后要设的选项：用户在桌宠右键菜单选过的优先；DeepSeek Harness 没选过就用桌面版设置里的模型。"""
    opts = dict(profile.get("acp_options") or {})
    pid = profile.get("provider")
    if profile.get("mode") != "api" and pid in ACP_HARNESS and "model" not in opts:
        m = harness_model(pid)
        if m:
            opts["model"] = m
    return opts


# API 那一边也能走 ACP 的家：用官方连接小程序（npm 包，装在 agents/<名字>/ 下），用户的 API 密钥经环境变量交给它。
# Claude：@agentclientprotocol/claude-agent-acp（Apache-2.0），只用 API 密钥，不碰订阅登录。
ACP_API = {"claude_code": {"dir": "claude", "entry": "node_modules/@agentclientprotocol/claude-agent-acp/dist/index.js",
                           "key_env": "ANTHROPIC_API_KEY", "model_env": "ANTHROPIC_MODEL", "base_env": "ANTHROPIC_BASE_URL",
                           "quiet_env": {"DISABLE_TELEMETRY": "1", "DISABLE_ERROR_REPORTING": "1"}}}
AGENTS_DIR = Path(__file__).resolve().parents[2] / "agents"


_installing = set()


def install_connector_later(name):
    """在后台装一个连接小程序（2026-12-12 用户定：Claude 的用到才下）。固定接口是命令行
    `python -m cuddlepuff.firstrun <名字>`（不 import firstrun）；每次运行桌宠只启动一次，输出记到 _logs/firstrun.log。"""
    import subprocess, sys
    if name in _installing:
        return
    _installing.add(name)
    logs = AGENTS_DIR.parent / "_logs"
    try:
        logs.mkdir(exist_ok=True)
        log = open(logs / "firstrun.log", "a", encoding="utf-8")
        flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
        subprocess.Popen([sys.executable, "-m", "cuddlepuff.firstrun", name], cwd=str(AGENTS_DIR.parent),
                         stdout=log, stderr=subprocess.STDOUT, stdin=subprocess.DEVNULL, creationflags=flags,
                         env=dict(__import__("os").environ, PYTHONIOENCODING="utf-8"))
    except OSError as e:
        print(f"[settings] connector install {name}: {e}", flush=True)


def acp_api_entry(pid, table=None):
    """这家 API 一边（table=ACP_CLI_HELPER 时是命令行一边）的 ACP 连接小程序入口文件；没装就返回 None。"""
    a = (ACP_API if table is None else table).get(pid)
    if not a:
        return None
    f = AGENTS_DIR / a["dir"] / a["entry"]
    return f if f.is_file() else None


def can_acp(profile):
    """这张卡当前这一边能不能走 ACP（新连接方式）。"""
    pid = profile.get("provider")
    if profile.get("mode") == "api":
        return pid in ACP_API
    return pid in ACP_ARGS or pid in ACP_CLI_EXE or pid in ACP_CLI_HELPER or pid in ACP_HARNESS


def acp_command(profile):
    """这张卡走 ACP 时的启动命令；不支持、没装、或用户关了“实时显示”就返回空。"""
    pid = profile.get("provider")
    if not profile.get("use_acp", True):
        return ""
    if profile.get("mode") == "api":
        f = acp_api_entry(pid)
        if not f and pid in ACP_API:
            install_connector_later(ACP_API[pid]["dir"])   # 用到才装（这一次先走普通 API，下次就有实时显示）
        return f'{_quote(find_exe("node"))} "{f}"' if f else ""
    if not has_cli(profile):
        return ""
    if pid in ACP_HARNESS:                           # 桌面版自带的命令行：直接起它的 exe 跑 ACP 模式
        h = ACP_HARNESS[pid]
        root = harness_root(pid, profile.get("cli_command", ""))
        if root is None:
            return ""
        cmd = f'"{root / h["exe"]}" --expose-internals "{root.joinpath(*h["cli_js"])}" --profile acp'
        patch = harness_patch(pid)
        return cmd + (f' --patch "{patch}"' if patch else "")
    exe = program_of(profile.get("cli_command", "")) or find_exe(PROVIDERS[pid]["cli"]["exe"])
    if pid in ACP_CLI_HELPER:                        # 连接小程序（node）去调用户自己的命令行程序
        f = acp_api_entry(pid, ACP_CLI_HELPER)
        return f'{_quote(find_exe("node"))} "{f}"' if f else ""
    if pid in ACP_CLI_EXE:                           # 和命令行程序放在一起的另一个程序
        name = ACP_CLI_EXE[pid]
        side = Path(exe).with_name(name + Path(exe).suffix) if exe and Path(exe).parent != Path(".") else None
        acp_exe = str(side) if side is not None and side.is_file() else find_exe(name)
        return _quote(acp_exe)
    if pid not in ACP_ARGS:
        return ""
    return f"{_quote(exe)} {ACP_ARGS[pid]}"


def why_unusable(profile):
    """这张卡为什么用不了：返回语言文件里的说明键；能用返回 ""。
    命令行一边要能找到程序（这家没有命令行版也算用不了）；API 一边要填地址，且（不是本机地址时）存了密钥。"""
    if profile.get("mode") == "cli":
        if not has_cli(profile):
            return "settings.card_no_cli"
        return "" if program_of(profile.get("cli_command", "")) else "settings.card_no_program"
    url = (profile.get("base_url") or "").lower()
    if not url:
        return "settings.card_no_url"
    local = "127.0.0.1" in url or "localhost" in url
    return "" if local or get_key(profile) else "settings.card_no_key"


def is_usable(profile):
    """设置好了、能直接用（原因见 why_unusable）。"""
    return not why_unusable(profile)


def acp_env(profile, key):
    """API 一边走 ACP 时交给连接小程序的环境变量：密钥、模型；地址不是官方默认的才给。"""
    pid = profile.get("provider")
    if profile.get("mode") != "api" and pid in ACP_HARNESS:
        return {"ELECTRON_RUN_AS_NODE": "1"}         # 和 dsh.cmd 一样：把这个 exe 当 Node 用，不开窗口
    if profile.get("mode") != "api":                 # 命令行一边：告诉连接小程序用户自己的命令行程序在哪
        h = ACP_CLI_HELPER.get(pid)
        if not h:
            return {}
        exe = program_of(profile.get("cli_command", "")) or find_exe(PROVIDERS[pid]["cli"]["exe"])
        env = {h["path_env"]: exe} if exe else {}
        if h.get("mode_env"):
            env[h["mode_env"]] = profile.get("agent_mode") or h["mode_default"]
        return env
    a = ACP_API.get(pid)
    if not a:
        return {}
    env = dict(a.get("quiet_env", {}))          # 不往外发使用统计（本项目的规矩：不带遥测）
    if key:
        env[a["key_env"]] = key
    if profile.get("model"):
        env[a["model_env"]] = profile["model"]
    url = (profile.get("base_url") or "").rstrip("/")
    if url and url != PROVIDERS[profile["provider"]]["api"].rstrip("/"):
        env[a["base_env"]] = url[:-3] if url.endswith("/v1") else url
    return env


# 设置里总是摆出来的几家主流（还没建档案的显示成虚线的“未设置”卡片，点一下就建好）；其余的从“＋ 新建连接档案”加。
# 美国四家 + 中国 DeepSeek + 欧洲 Mistral + 俄罗斯 YandexGPT（用户 2026-12-11 定）
FEATURED = ["claude_code", "codex", "gemini", "grok", "deepseek", "mistral", "yandex"]
PRESETS = {k: v for k, v in PROVIDERS.items() if v["cli"] and v["cli"]["exe"]}   # 有命令行预设的几家

# 常见的装机位置（不在 PATH 里时用来找到程序）；找不到就留程序名，用户自己改成完整路径
_KNOWN_DIRS = {"claude": [".local/bin"], "grok": [".grok/bin"], "agy": ["AppData/Local/agy/bin", ".local/bin"], "codex": ["AppData/Local/Programs/OpenAI/Codex/bin"], "vibe": [".local/bin"]}


def provider_name(pid):
    return PROVIDERS[pid]["name"] or t(f"profile.provider_{pid}")


def needs_project(profile):
    """这一家还要填“目录 ID”（目前只有 Yandex）。"""
    return bool(PROVIDERS.get(profile.get("provider"), {}).get("project"))


def api_model(profile):
    """真正发给 API 的模型名：Yandex 只填了短名（如 yandexgpt/latest）时补成 gpt://<目录ID>/短名。"""
    m = profile.get("model", "")
    if needs_project(profile) and profile.get("project") and m and "://" not in m:
        return f"gpt://{profile['project']}/{m}"
    return m


def has_cli(profile):
    return PROVIDERS.get(profile.get("provider"), PROVIDERS["custom"])["cli"] is not None


def find_exe(exe):
    """先在 PATH 里找，再看常见安装位置；返回完整路径，找不到返回原名。"""
    import os, shutil
    from pathlib import Path
    if exe == "node":                            # 桌宠自带的便携 Node（cuddlepuff/firstrun 第一次启动时装的，位置是固定约定）优先
        own = AGENTS_DIR.parent / "runtime" / "node" / ("node.exe" if os.name == "nt" else "bin/node")
        if own.is_file():
            return str(own)
    hit = shutil.which(exe)
    if hit:
        return hit
    for d in _KNOWN_DIRS.get(exe, []):
        for name in (exe + ".exe", exe + ".cmd", exe):
            p = Path.home() / d / name
            if p.exists():
                return str(p)
    for pid, h in ACP_HARNESS.items():            # 桌面版自带的命令行（如 DeepSeek Harness 的 dsh）：在它的安装文件夹里
        if Path(h["bin"][-1]).stem == exe:
            root = harness_root(pid)
            if root is not None and root.joinpath(*h["bin"]).is_file():
                return str(root.joinpath(*h["bin"]))
    return exe


def _quote(path):
    return f'"{path}"' if " " in path else path


def apply_cli_preset(profile, pid):
    """按这一家的命令行预设填好命令（程序名换成本机找到的完整路径）。"""
    pre = PROVIDERS[pid]["cli"]
    if not pre or not pre["exe"]:
        return profile
    exe = _quote(find_exe(pre["exe"]))
    def fill(cmd):
        return (exe + cmd[len(pre["exe"]):]) if cmd.startswith(pre["exe"]) else cmd
    profile.update(cli_command=fill(pre["cli_command"]), cli_continue=pre["cli_continue"],
                   cli_continue_command=fill(pre["cli_continue_command"]) if pre["cli_continue_command"] else "")
    if pid in ACP_HARNESS and harness_patch(pid):     # 备用的一问一答也用用户在桌面版里选的模型
        profile["cli_command"] = profile["cli_command"].replace("{prompt}", f'--patch "{harness_patch(pid)}" {{prompt}}')
    return profile


def set_provider(profile, pid):
    """换成某一家：命令行按预设重填；API 地址空着或还是别家的默认地址时，换成这家的官方地址。"""
    old_defaults = {p["api"] for p in PROVIDERS.values()} | {u for r in REGIONS.values() for u in r.values()}
    profile["provider"] = pid
    apply_cli_preset(profile, pid)
    if not profile.get("base_url") or profile.get("base_url") in old_defaults:
        profile["base_url"] = PROVIDERS[pid]["api"]
        profile.pop("region", None)
        if pid in REGIONS:
            set_region(profile, next(iter(REGIONS[pid])))
    if PROVIDERS[pid]["cli"] is None:
        profile["mode"] = "api"
    return profile


def new_profile(pid="custom", name=""):
    p = {"id": uuid.uuid4().hex[:8], "name": name or provider_name(pid), "provider": pid,
         # 借壳的卡（本地模型）：新建时默认 API（多数用户没装那个壳），装了的自己把滑杆拨到本机
         "mode": "cli" if PROVIDERS[pid]["cli"] is not None and pid not in ACP_HARNESS and PROVIDERS[pid].get("default_mode") != "api" else "api",
         "cli_command": "", "cli_continue": "", "cli_continue_command": "",
         "base_url": "", "model": "", "remember_key": True}
    return set_provider(p, pid)


def _provider_of_url(url):
    host = (url or "").lower()
    for pid in ORDER:
        api = PROVIDERS[pid]["api"]
        if pid not in ("local", "custom", "ollama", "lmstudio") and api and api.split("/")[2] in host:
            return pid
    for pid, regs in REGIONS.items():
        if any(u.split("/")[2] in host for u in regs.values()):
            return pid
    if "127.0.0.1" in host or "localhost" in host:
        if ":11434" in host:
            return "ollama"
        if ":1234/" in host or host.endswith(":1234"):
            return "lmstudio"
        return "local"
    return "custom"


def _provider_of_cmd(cmd):
    c = (cmd or "").lower()
    for pid, pr in PRESETS.items():
        if pr["cli"]["exe"] in c:
            return pid
    return "custom"


def upgrade(profiles, active):
    """旧样式（每种接法一张卡：kind=cli/local/cloud）→ 新样式（每家一张卡，里面分命令行/API）。
    同一家的命令行卡和 API 卡合成一张；密钥跟着搬。返回 (新列表, 正在用的 id)。"""
    if all("provider" in p for p in profiles):
        return profiles, active
    out, by_pid, new_active = [], {}, active
    for p in profiles:
        if "provider" in p:
            out.append(p); continue
        if p.get("kind") == "cli":
            pid = p.get("preset") if p.get("preset") in PROVIDERS else _provider_of_cmd(p.get("cli_command"))
            q = dict(p, provider=pid, mode="cli"); q.pop("kind", None); q.pop("preset", None)
            q.setdefault("base_url", ""); q["base_url"] = q.get("base_url") or (PROVIDERS[pid]["api"] if pid != "custom" else "")
            q.setdefault("model", ""); q.setdefault("remember_key", True)
            out.append(q); by_pid.setdefault(pid, q)
    for p in profiles:
        if "provider" in p or p.get("kind") == "cli":
            continue
        pid = "local" if p.get("kind") == "local" else _provider_of_url(p.get("base_url"))
        target = by_pid.get(pid) if pid not in ("local", "custom") else None
        if target is not None:            # 并进这家的卡片的 API 一边
            target.update(base_url=p.get("base_url", ""), model=p.get("model", ""), remember_key=p.get("remember_key", True))
            key = get_key(p)
            if key:
                set_key(target, key); delete_keys([p])
            if active == p["id"]:
                new_active = target["id"]; target["mode"] = "api"
        else:
            q = {"id": p["id"], "name": p.get("name") or provider_name(pid), "provider": pid, "mode": "api",
                 "cli_command": "", "cli_continue": "", "cli_continue_command": "",
                 "base_url": p.get("base_url", ""), "model": p.get("model", ""), "remember_key": p.get("remember_key", True)}
            if pid in PRESETS:                # 这家有命令行：另一边也按预设填好，滑过去就能用
                apply_cli_preset(q, pid)
                if q["name"] == p.get("model"):   # 名字是当初按模型名自动起的 → 改成这家的名字
                    q["name"] = provider_name(pid)
            if active == p["id"]:
                new_active = q["id"]
            out.append(q)
    return out, new_active


def dedupe(profiles, active):
    """每家只留一张卡（自定义、本地模型除外）。重复的：留正在用的那张，否则留第一张；
    留下的那张没有密钥而重复的有，就把密钥搬过来。返回 (新列表, 正在用的 id, 是否改过)。"""
    out, keep, changed = [], {}, False
    for x in profiles:
        pid = x.get("provider")
        if pid in ("custom", "local") or pid not in keep:
            keep.setdefault(pid, x); out.append(x); continue
        first = keep[pid]
        if x["id"] == active:                      # 重复的那张正在用：留它，换掉前面那张
            out[out.index(first)] = x; keep[pid] = x; x, first = first, x
        try:
            if not get_key(first) and get_key(x):
                set_key(first, get_key(x))
            delete_keys([x])
        except Exception:
            pass
        if active == x["id"]:
            active = first["id"]
        changed = True
    return out, active, changed


def migrate(brain):
    """更旧的版本只有一套“大脑”设置：先拆成旧样式档案，再升级成新样式。返回 (档案列表, 正在用的 id, 旧密钥)。"""
    old, active = [], None
    cli = {"id": uuid.uuid4().hex[:8], "kind": "cli", "name": "", "cli_command": brain.get("cli_command", ""),
           "cli_continue": brain.get("cli_continue", ""), "cli_continue_command": "", "preset": _provider_of_cmd(brain.get("cli_command"))}
    cli["name"] = provider_name(cli["preset"]) if cli["preset"] != "custom" else t("profile.cli")
    old.append(cli); active = cli["id"]
    kind = brain.get("kind") or ("cli" if brain.get("mode") == "cli" else "local")
    old_key = None
    if brain.get("model") or kind in ("local", "cloud"):
        k = kind if kind in ("local", "cloud") else ("cloud" if brain.get("api_key") else "local")
        o = {"id": uuid.uuid4().hex[:8], "kind": k, "name": brain.get("model") or t("profile.cloud" if k == "cloud" else "profile.local"),
             "base_url": brain.get("base_url", ""), "model": brain.get("model", ""), "remember_key": True}
        old.append(o)
        if kind in ("local", "cloud"):
            active = o["id"]
        if brain.get("api_key"):
            old_key = (o["id"], brain["api_key"])
    if old_key:                            # 先把密钥挂在旧档案上，升级时会跟着搬
        try:
            set_key(next(x for x in old if x["id"] == old_key[0]), old_key[1])
        except Exception:
            pass
    new, active = upgrade(old, active)
    return new, active, old_key


def program_of(cmd):
    """命令里的程序（路径带空格没加引号也能认出来）；找不到返回空。"""
    import shlex, shutil
    from pathlib import Path
    try:
        parts = shlex.split(cmd, posix=False)
    except ValueError:
        parts = cmd.split()
    if not parts:
        return ""
    first = parts[0].strip('"')
    if Path(first).is_file() or shutil.which(first):
        return first
    for i in range(1, len(parts)):
        cand = " ".join(parts[: i + 1]).strip('"')
        if Path(cand).is_file():
            return cand
    return ""


def repair(profile):
    """预设那几家的命令行程序找不到了（比如软件更新后带版本号的旧路径没了）：按预设在本机重新找、重新填。
    自定义命令不动；这台电脑上也找不到这个程序时不动。改了返回 True。"""
    pid = profile.get("provider")
    if pid in PRESETS and not profile.get("cli_command"):   # 以前只有 API 的卡（本地模型、Gemini）新加了命令行一边：本机装了就填好
        if find_exe(PRESETS[pid]["cli"]["exe"]) == PRESETS[pid]["cli"]["exe"]:
            return False
        apply_cli_preset(profile, pid)
        return True
    if pid not in PRESETS or not profile.get("cli_command"):
        return False
    if program_of(profile.get("cli_command", "")):
        return False
    exe = PRESETS[pid]["cli"]["exe"]
    if find_exe(exe) == exe:
        return False
    apply_cli_preset(profile, pid)
    return True


# ---- 密钥 ----
def get_key(profile):
    if profile["id"] in _memory_keys:
        return _memory_keys[profile["id"]]
    if profile.get("remember_key", True):
        try:
            import keyring
            return keyring.get_password(SERVICE, profile["id"]) or ""
        except Exception:
            return ""
    return ""


def set_key(profile, key):
    """记住：存进系统保管处；不记住：只放内存，并把系统里旧的删掉。"""
    import keyring
    _memory_keys.pop(profile["id"], None)
    if profile.get("remember_key", True):
        if key:
            keyring.set_password(SERVICE, profile["id"], key)
        else:
            _delete(profile["id"])
    else:
        if key:
            _memory_keys[profile["id"]] = key
        _delete(profile["id"])


def _delete(pid):
    try:
        import keyring
        keyring.delete_password(SERVICE, pid)
    except Exception:
        pass


def delete_keys(profiles):
    """只删这几份档案的密钥（删掉档案时用）。"""
    for p in profiles:
        _delete(p["id"]); _memory_keys.pop(p["id"], None)


def clear_all_keys(profiles):
    """清除所有密钥：系统保管处里本程序存的、内存里的都删掉。"""
    for p in profiles:
        _delete(p["id"])
    _memory_keys.clear()
