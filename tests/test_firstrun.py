"""首次准备（cuddlepuff/firstrun）：不联网，只测约定和出错时的行为。"""
import ast, io, json, re
from pathlib import Path

import pytest

from cuddlepuff import firstrun
from cuddlepuff.settings import profiles

ROOT = Path(__file__).resolve().parents[1]


def test_agent_table_matches_profiles():
    """装的位置和入口文件要和 settings 找的地方一模一样。"""
    claude = profiles.ACP_API["claude_code"]
    codex = profiles.ACP_CLI_HELPER["codex"]
    assert firstrun.AGENTS["claude"]["entry"] == claude["entry"] and claude["dir"] == "claude"
    assert firstrun.AGENTS["codex"]["entry"] == codex["entry"] and codex["dir"] == "codex"
    assert firstrun.AGENTS_DIR == profiles.AGENTS_DIR
    assert firstrun.AGENTS["codex"]["omit_optional"] and not firstrun.AGENTS["claude"]["omit_optional"]


def test_lockfiles_ship_with_project():
    for name in firstrun.AGENTS:
        assert (firstrun.AGENTS_DIR / name / "package-lock.json").is_file()
        assert (firstrun.AGENTS_DIR / name / "package.json").is_file()


def test_node_packages_pinned():
    for (system, arch), (suffix, sha) in firstrun.NODE_PACKAGES.items():
        assert re.fullmatch(r"[0-9a-f]{64}", sha)
        assert suffix.endswith((".zip", ".tar.gz"))
    assert re.fullmatch(r"v\d+\.\d+\.\d+", firstrun.NODE_VERSION)


def test_settings_prefers_own_node(tmp_path, monkeypatch):
    """settings 按固定位置找自带 Node，和 firstrun 放的位置一致。"""
    fake_root = tmp_path
    monkeypatch.setattr(profiles, "AGENTS_DIR", fake_root / "agents")
    own = fake_root / "runtime" / "node" / firstrun.node_exe().relative_to(firstrun.NODE_DIR)
    own.parent.mkdir(parents=True)
    own.write_text("")
    assert Path(profiles.find_exe("node")) == own


def test_main_skips_when_ready(monkeypatch):
    monkeypatch.setattr(firstrun, "node_ready", lambda: True)
    monkeypatch.setattr(firstrun, "agent_ready", lambda n: True)
    monkeypatch.setattr(firstrun, "ensure_node", lambda: pytest.fail("不该再装"))
    assert firstrun.main() == 0


def test_main_never_blocks_pet(monkeypatch, capsys):
    monkeypatch.setattr(firstrun, "node_ready", lambda: False)
    def boom():
        raise OSError("no network")
    monkeypatch.setattr(firstrun, "ensure_node", boom)
    assert firstrun.main() == 0
    assert "no network" in capsys.readouterr().out


def test_one_agent_failing_does_not_stop_the_other(monkeypatch):
    done = []
    monkeypatch.setattr(firstrun, "node_ready", lambda: False)
    monkeypatch.setattr(firstrun, "ensure_node", lambda: True)
    def fake(n):
        done.append(n)
        if n == "claude":
            raise RuntimeError("npm broke")
        return True
    monkeypatch.setattr(firstrun, "ensure_agent", fake)
    assert firstrun.main(["claude", "codex"]) == 0
    assert done == ["claude", "codex"]


def test_bad_checksum_is_discarded(tmp_path, monkeypatch):
    class R(io.BytesIO):
        headers = {"Content-Length": "5"}
        def __enter__(self): return self
        def __exit__(self, *a): return False
    monkeypatch.setattr(firstrun.urllib.request, "urlopen", lambda url, timeout: R(b"hello"))
    dest = tmp_path / "node.zip"
    with pytest.raises(ValueError):
        firstrun._download("https://example.invalid/x", dest, "0" * 64)
    assert not dest.exists()


def test_imports_only_stdlib_and_i18n():
    """固定接口：只用标准库和公共部分 i18n，不碰别的模块。"""
    for f in (ROOT / "cuddlepuff" / "firstrun").glob("*.py"):
        for n in ast.walk(ast.parse(f.read_text(encoding="utf-8"))):
            if isinstance(n, ast.ImportFrom) and n.module and n.module.startswith("cuddlepuff"):
                assert n.module in ("cuddlepuff.i18n", "cuddlepuff.firstrun"), f"{f.name}: {n.module}"


def test_texts_in_all_locales():
    keys = set(re.findall(r't\("(firstrun\.[a-z_]+)"', (ROOT / "cuddlepuff" / "firstrun" / "__init__.py").read_text(encoding="utf-8")))
    assert keys
    for p in (ROOT / "cuddlepuff" / "i18n" / "locales").glob("*.json"):
        missing = keys - set(json.loads(p.read_text(encoding="utf-8")))
        assert not missing, f"{p.name} 缺 {missing}"


def test_launchers_run_firstrun_before_pet():
    for name in ("Cuddlepuff.bat", "Cuddlepuff.command"):
        lines = [l for l in (ROOT / name).read_text(encoding="utf-8").splitlines() if "-m cuddlepuff" in l and not l.lstrip().startswith(("rem", "#"))]
        assert len(lines) == 2 and "cuddlepuff.firstrun" in lines[0] and "firstrun" not in lines[1], lines
    assert (ROOT / "Cuddlepuff.bat").read_bytes()[:3] != b"\xef\xbb\xbf"     # bat 文件开头不能有 BOM，否则第一行坏掉
    assert b"\r\n" not in (ROOT / "Cuddlepuff.command").read_bytes()        # Mac 脚本只能是 LF


def test_claude_is_lazy_codex_is_not(monkeypatch):
    """启动时只管不是 lazy 的（Codex 随包带）；Claude 要点名才装。"""
    got = []
    monkeypatch.setattr(firstrun, "node_ready", lambda: False)
    monkeypatch.setattr(firstrun, "ensure_node", lambda: True)
    monkeypatch.setattr(firstrun, "ensure_agent", lambda n: got.append(n) or True)
    firstrun.main()
    assert got == ["codex"]
    got.clear()
    firstrun.main(["claude"])
    assert got == ["claude"]
    got.clear()
    firstrun.main(["nonsense"])
    assert got == []


def test_claude_card_triggers_install_only_when_missing(tmp_path, monkeypatch, _no_real_connector_install):
    monkeypatch.setattr(profiles, "AGENTS_DIR", tmp_path / "agents")
    card = {"provider": "claude_code", "mode": "api", "use_acp": True}
    assert profiles.acp_command(card) == ""
    assert _no_real_connector_install == ["claude"]
    entry = tmp_path / "agents" / "claude" / profiles.ACP_API["claude_code"]["entry"]
    entry.parent.mkdir(parents=True); entry.write_text("")
    _no_real_connector_install.clear()
    assert str(entry) in profiles.acp_command(card)
    assert _no_real_connector_install == []
    profiles.acp_command({"provider": "claude_code", "mode": "api", "use_acp": False})   # 用户关了实时显示：不装
    assert _no_real_connector_install == []
