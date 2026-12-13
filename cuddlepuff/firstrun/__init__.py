"""首次准备（2026-12-12 用户定：别人装桌宠时只自己装各家智能体程序，中间的连接程序全自动）。
启动脚本（Cuddlepuff.bat / .command）在装好 Python 环境后、打开桌宠前跑：python -m cuddlepuff.firstrun

做两件事，都只在缺的时候做，做过一次以后几秒跳过：
  1. 便携 Node：从 nodejs.org 下载官方包，按写死的 SHA-256 核对，解到 <项目>/runtime/node/
     （Windows：runtime/node/node.exe；Mac：runtime/node/bin/node）。电脑上原来有没有 Node 都不碰。
  2. 连接小程序：用这份 Node 自带的 npm，按 agents/<名字>/package-lock.json 锁定的版本 npm ci 装进 agents/<名字>/。
     Claude 的连接小程序里有 Anthropic 的原生程序（授权“保留所有权利”），不能随包转发，所以只能这样从官方装。

结构约定（固定接口，别的模块不 import 这里）：
  - 只写 <项目>/runtime/ 和 <项目>/agents/*/node_modules/；
  - settings/profiles.py 按“runtime/node 这个位置”找 Node（不 import 本模块）；
  - 只用标准库和 i18n（公共部分），失败只打印原因、退出码永远是 0，桌宠照常打开（那两张卡片会显示用不了的原因）。"""
import hashlib, os, platform, shutil, subprocess, tarfile, tempfile, urllib.request, zipfile
from pathlib import Path

from cuddlepuff.i18n import t

ROOT = Path(__file__).resolve().parents[2]
RUNTIME = ROOT / "runtime"
NODE_DIR = RUNTIME / "node"
AGENTS_DIR = ROOT / "agents"

# Node 官方长期支持版（2026-12-12 查 nodejs.org/dist/index.json：v26.15.0 "Lithium"），校验码抄自同一版本的 SHASUMS256.txt
NODE_VERSION = "v26.15.0"
NODE_PACKAGES = {
    ("Windows", "x64"): ("win-x64.zip", "879421a4c4fc4c77a55c8e12ac1e1dadb3c4d4a52292d89d86a853468ba97f53"),
    ("Darwin", "arm64"): ("darwin-arm64.tar.gz", "6de622de10ad1bd66a25d6d5d9cef09aafc9b9985a79e83dfa0d52f0c93be406"),
    ("Darwin", "x64"): ("darwin-x64.tar.gz", "4cb7bb2d4757f21159359588d340a77df31c6055af4948e0891de910474f7f06"),
}

# 要装的连接小程序：装好后的入口文件（和 settings/profiles.py 的 ACP_API / ACP_CLI_HELPER 一致，测试里对过）、
# 装的时候要不要去掉可选依赖（Codex 去掉它顺带的 490 MB Codex 程序；Claude 不能去，原生程序就是可选依赖）
# lazy=True：启动时不装，用户第一次用到这家卡片时由 settings 在后台跑 `python -m cuddlepuff.firstrun <名字>` 再装
# （2026-12-12 用户定：不用 Claude 的人就永远不下）；Codex 的随发布包带着，启动时只是确认一下在不在
AGENTS = {
    "claude": {"entry": "node_modules/@agentclientprotocol/claude-agent-acp/dist/index.js", "omit_optional": False, "lazy": True},
    "codex": {"entry": "node_modules/@agentclientprotocol/codex-acp/dist/index.js", "omit_optional": True, "lazy": False},
}


def _arch():
    m = platform.machine().lower()
    return "arm64" if m in ("arm64", "aarch64") else "x64"


def node_package():
    """这台电脑要下的 Node 包：(文件名, 校验码)；不支持的系统返回 None。"""
    hit = NODE_PACKAGES.get((platform.system(), _arch()))
    if not hit:
        return None
    suffix, sha = hit
    return f"node-{NODE_VERSION}-{suffix}", sha


def node_exe():
    """桌宠自带的 node 程序（位置是固定约定）。"""
    return NODE_DIR / ("node.exe" if os.name == "nt" else "bin/node")


def npm_cli():
    """自带 Node 里的 npm（用 node 直接跑它的 js，不依赖 PATH）。"""
    base = NODE_DIR / ("node_modules" if os.name == "nt" else "lib/node_modules")
    return base / "npm" / "bin" / "npm-cli.js"


def node_ready():
    return node_exe().is_file() and npm_cli().is_file()


def agent_ready(name):
    return (AGENTS_DIR / name / AGENTS[name]["entry"]).is_file()


def _download(url, dest, sha):
    """下载到 dest，边下边算 SHA-256；对不上就删掉并报错。"""
    h = hashlib.sha256()
    with urllib.request.urlopen(url, timeout=60) as r, open(dest, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done, shown = 0, -1
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk); h.update(chunk); done += len(chunk)
            pct = done * 100 // total if total else 0
            if pct // 10 != shown:
                shown = pct // 10
                print(t("firstrun.progress", done=done >> 20, total=total >> 20), flush=True)
    if h.hexdigest() != sha:
        dest.unlink(missing_ok=True)
        raise ValueError(t("firstrun.bad_hash"))


def ensure_node():
    """缺 Node 就下载解压；成功返回 True。"""
    if node_ready():
        return True
    pkg = node_package()
    if not pkg:
        print(t("firstrun.node_unsupported", system=platform.system(), arch=_arch()))
        return False
    name, sha = pkg
    print(t("firstrun.node_start", version=NODE_VERSION), flush=True)
    RUNTIME.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=RUNTIME) as tmp:
        tmp = Path(tmp)
        archive = tmp / name
        _download(f"https://nodejs.org/dist/{NODE_VERSION}/{name}", archive, sha)
        out = tmp / "x"
        if name.endswith(".zip"):
            with zipfile.ZipFile(archive) as z:
                z.extractall(out)
        else:
            with tarfile.open(archive) as z:
                z.extractall(out, filter="tar")
        inner = next(out.iterdir())               # 包里只有一个 node-vX-<系统> 文件夹
        if NODE_DIR.exists():
            shutil.rmtree(NODE_DIR)
        shutil.move(str(inner), str(NODE_DIR))
    ok = node_ready()
    print(t("firstrun.node_done") if ok else t("firstrun.node_failed", reason="node / npm"), flush=True)
    return ok


def ensure_agent(name):
    """缺这个连接小程序就按锁定的版本装；成功返回 True。"""
    if agent_ready(name):
        return True
    folder = AGENTS_DIR / name
    if not (folder / "package-lock.json").is_file():
        print(t("firstrun.agent_failed", name=name, reason="package-lock.json"))
        return False
    print(t("firstrun.agent_start", name=name), flush=True)
    cmd = [str(node_exe()), str(npm_cli()), "ci", "--no-audit", "--no-fund", "--loglevel=error"]
    if AGENTS[name]["omit_optional"]:
        cmd.append("--omit=optional")
    env = dict(os.environ, PATH=str(node_exe().parent) + os.pathsep + os.environ.get("PATH", ""))
    r = subprocess.run(cmd, cwd=folder, env=env)
    ok = r.returncode == 0 and agent_ready(name)
    print(t("firstrun.agent_done", name=name) if ok else t("firstrun.agent_failed", name=name, reason=f"npm {r.returncode}"), flush=True)
    return ok


def main(names=None):
    """names 为空：启动时的准备（Node + 不是 lazy 的连接小程序）；names=["claude"]：用到时才装的那一个。
    任何一步失败只打印原因，退出码永远是 0，不拦着桌宠。"""
    names = [n for n in (names or [n for n, a in AGENTS.items() if not a["lazy"]]) if n in AGENTS]
    if node_ready() and all(agent_ready(n) for n in names):
        return 0
    try:
        if ensure_node():
            for n in names:
                try:
                    ensure_agent(n)
                except Exception as e:          # 一个装不上不影响另一个
                    print(t("firstrun.agent_failed", name=n, reason=e))
    except Exception as e:
        print(t("firstrun.node_failed", reason=e))
    print(t("firstrun.finished"))
    return 0
