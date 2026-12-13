"""打发布包（2026-12-12 用户定：别人装桌宠时只自己装各家智能体程序，其余能带的都带上）。
用法：python _tools/make_release.py [--go]     不加 --go 只列清单、做检查，不写文件

包里带：
  - 程序：cuddlepuff/、启动脚本、pyproject.toml、uv.lock、README、角色、彩蛋视频、资源、vendor（含 LICENSE / NOTICE）
  - MOSS-TTS-Nano 朗读模型（Apache-2.0）：从 %APPDATA%/Cuddlepuff/models/moss-tts-nano 复制到包里的 models/moss-tts-nano
  - Codex 连接小程序（@agentclientprotocol/codex-acp，Apache-2.0）：agents/codex 整个带上，含 node_modules
  - Claude 连接小程序：只带 package.json / package-lock.json —— 它里面的 Anthropic 原生程序授权“保留所有权利”，不能转发，
    用户第一次用到 Claude 卡片时才在后台从 npm 官方装（cuddlepuff/firstrun claude）；便携 Node 第一次启动时由 firstrun 下载
  - uv（MIT / Apache-2.0）：bin/uv.exe，Cuddlepuff.bat 用它装 Python 环境（Python 本身也由 uv 自动下），用户什么都不用装
不带：_work、_tools、_logs、_inbox、tests、.venv、runtime、HANDOFF、qc_report、__pycache__
包名 Cuddlepuff_<日期>_<序号>.zip，放项目文件夹旁边的 cuddlepuff_release\\，不覆盖。"""
import datetime, os, shutil, sys, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT_DIR = ROOT.parent / "cuddlepuff_release"   # 项目文件夹旁边（不写死本机盘符）
VERSION = __import__("re").search(r'__version__ = "([^"]+)"', (ROOT / "cuddlepuff" / "__init__.py").read_text(encoding="utf-8"))[1]
MODELS_SRC = Path(os.environ.get("APPDATA", "")) / "Cuddlepuff" / "models" / "moss-tts-nano"

TOP_FILES = ["Cuddlepuff.bat", "Cuddlepuff.command", "pyproject.toml", "uv.lock", "README.md", "README_zh.md", "LICENSE", ".gitignore"]
TOP_DIRS = ["cuddlepuff", "characters", "video_clips", "assets", "resources", "vendor"]
SKIP_PARTS = {"__pycache__", ".cache", ".pytest_cache", ".git", ".git_vendor_original"}   # vendor 原仓库的 git 记录不带（2026-12-13）
SKIP_NAMES = {".gitattributes", "sample.psd", "sample2.psd"}                                # vendor 自带的示例 PSD 不带（2026-12-13）


def _walk(base, arc_base):
    for p in sorted(base.rglob("*")):
        if p.is_file() and not (set(p.relative_to(base).parts) & SKIP_PARTS) and p.name not in SKIP_NAMES and p.suffix != ".pyc":
            yield p, f"{arc_base}/{p.relative_to(base).as_posix()}"


def plan():
    """(源文件, 包里的路径) 清单。"""
    items = [(ROOT / f, f) for f in TOP_FILES]
    for d in TOP_DIRS:
        items += [(s, a) for s, a in _walk(ROOT / d, d)
                  if not (d == "characters" and a.split("/")[1].startswith(("u_", "tmp")))]   # 用户自己导入的形象（u_…）、导入时的临时文件夹不打进包
    for f in ("package.json", "package-lock.json"):
        items.append((ROOT / "agents" / "claude" / f, f"agents/claude/{f}"))
    items += list(_walk(ROOT / "agents" / "codex", "agents/codex"))
    items += list(_walk(MODELS_SRC, "models/moss-tts-nano"))
    uv = shutil.which("uv")                         # 随包的 uv（MIT / Apache-2.0，授权文件在 vendor/uv），用户不用自己装
    items.append((Path(uv) if uv else ROOT / "bin" / "uv.exe", "bin/uv.exe"))
    return items


def check(items):
    """发布前检查：该有的都有，不该有的一个没有。返回问题列表。"""
    names = {a for _, a in items}
    problems = [f"源文件不在：{s}" for s, _ in items if not s.is_file()]
    must = ["Cuddlepuff.bat", "Cuddlepuff.command", "cuddlepuff/firstrun/__init__.py",
            "agents/claude/package-lock.json", "agents/codex/package-lock.json",
            "agents/codex/node_modules/@agentclientprotocol/codex-acp/dist/index.js",
            "vendor/moss_tts_nano_onnx/LICENSE", "vendor/moss_tts_nano_onnx/NOTICE",
            "LICENSE", "README_zh.md", "bin/uv.exe", "vendor/uv/LICENSE-MIT", "vendor/uv/LICENSE-APACHE",
            "models/moss-tts-nano/MOSS-TTS-Nano-100M-ONNX/moss_tts_global_shared.data",
            "models/moss-tts-nano/MOSS-Audio-Tokenizer-Nano-ONNX/moss_audio_tokenizer_encode.data"]
    problems += [f"缺：{m}" for m in must if m not in names]
    banned = ("agents/claude/node_modules/", "runtime/", "_work/", "_tools/", "_logs/", "_inbox/", "tests/", ".venv/")
    problems += [f"不该带：{a}" for a in names if a.startswith(banned) or a in ("HANDOFF.md", "qc_report.md")]
    problems += [f"不该带：{a}" for a in names
                 if set(a.split("/")) & {".git", ".git_vendor_original"} or a.rsplit("/", 1)[-1] in ("sample.psd", "sample2.psd")]
    return problems


def next_name():
    day = datetime.date.today().strftime("%Y%m%d")
    n = 1
    while (OUT_DIR / f"Cuddlepuff_v{VERSION}_{day}_{n:03d}.zip").exists():   # 包名带版本号
        n += 1
    return OUT_DIR / f"Cuddlepuff_v{VERSION}_{day}_{n:03d}.zip"


if __name__ == "__main__":
    items = plan()
    total = sum(s.stat().st_size for s, _ in items if s.is_file())
    by_top = {}
    for s, a in items:
        if s.is_file():
            k = "/".join(a.split("/")[:2]) if a.startswith(("agents/", "models/")) else a.split("/")[0]
            by_top[k] = by_top.get(k, 0) + s.stat().st_size
    for k, v in sorted(by_top.items(), key=lambda x: -x[1]):
        print(f"  {k:32s} {v / 2**20:8.1f} MB")
    print(f"共 {len(items)} 个文件，{total / 2**20:.0f} MB（压缩前）")
    probs = check(items)
    for p in probs:
        print("  问题：", p)
    if probs:
        sys.exit(1)
    print("检查通过")
    if "--go" not in sys.argv:
        sys.exit(0)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    z = next_name()
    with zipfile.ZipFile(z, "w", zipfile.ZIP_DEFLATED, compresslevel=6) as zf:
        for s, a in items:
            zf.write(s, f"Cuddlepuff/{a}")
    with zipfile.ZipFile(z) as zf:                     # 写完再打开核对一遍
        bad = zf.testzip()
        assert bad is None, bad
        assert len(zf.namelist()) == len(items)
    print(z, f"{z.stat().st_size / 2**20:.0f} MB")
