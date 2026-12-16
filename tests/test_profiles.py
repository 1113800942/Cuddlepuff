import json
import pytest
import keyring
from keyring.backend import KeyringBackend
from cuddlepuff import settings, brain, bus
from cuddlepuff.settings import profiles


class MemKeyring(KeyringBackend):
    priority = 1
    def __init__(self):
        super().__init__(); self.d = {}
    def get_password(self, s, u): return self.d.get((s, u))
    def set_password(self, s, u, p): self.d[(s, u)] = p
    def delete_password(self, s, u): self.d.pop((s, u), None)


@pytest.fixture
def mem(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    old = keyring.get_keyring(); k = MemKeyring(); keyring.set_keyring(k)
    profiles._memory_keys.clear()
    yield k
    keyring.set_keyring(old)


def test_migrate_old_brain_merges_cli_and_api_of_same_provider(mem):
    """旧“大脑”：命令行是 Grok、云端 API 是 x.ai → 合成一张 Grok 卡，正在用 API 那一边；密钥搬进保管处。"""
    p = settings.path(); p.parent.mkdir(parents=True)
    p.write_text(json.dumps({"brain": {"mode": "openai", "kind": "cloud", "cli_command": "grok -p {prompt}",
                                       "base_url": "https://api.x.ai/v1", "model": "grok-4", "api_key": "xai-secret"}}), encoding="utf-8")
    s = settings.load()
    assert len(s["profiles"]) == 1
    g = s["profiles"][0]
    assert g["provider"] == "grok" and g["mode"] == "api" and g["base_url"] == "https://api.x.ai/v1"
    assert "xai-secret" not in p.read_text(encoding="utf-8")
    b = settings.active_brain()
    assert b["mode"] == "openai" and b["api_key"] == "xai-secret" and b["model"] == "grok-4"


def test_upgrade_old_card_style(mem):
    """上一版的样式（每种接法一张卡）：Codex 命令行卡 + Claude 云端卡 → Codex 卡（命令行）+ 单独一张 Claude API 卡。"""
    old = [{"id": "a", "kind": "cli", "name": "Codex", "preset": "codex", "cli_command": "codex exec {prompt}", "cli_continue": "", "cli_continue_command": ""},
           {"id": "b", "kind": "cloud", "name": "claude-opus-5-5", "base_url": "https://api.anthropic.com/v1", "model": "claude-opus-5-5", "remember_key": True}]
    profiles.set_key(old[1], "sk-ant")
    new, active = profiles.upgrade(old, "b")
    assert [x["provider"] for x in new] == ["codex", "claude_code"]
    assert active == "b" and new[1]["mode"] == "api" and profiles.get_key(new[1]) == "sk-ant"
    assert new[1]["name"] == "Claude" and new[1]["cli_command"]     # 另一边（命令行）也填好了


def test_switch_mode_on_one_card(mem, monkeypatch, tmp_path):
    monkeypatch.setattr(profiles, "AGENTS_DIR", tmp_path / "none")     # 这里只测普通接法
    s = settings.load()
    c = profiles.new_profile("claude_code"); c.update(model="claude-opus-5-5")
    s["profiles"] = [c]; s["active_profile"] = c["id"]; settings.save(s)
    assert settings.active_brain()["mode"] == "cli"
    s = settings.load(); s["profiles"][0]["mode"] = "api"; settings.save(s)
    b = settings.active_brain()
    assert b["mode"] == "openai" and b["base_url"] == "https://api.anthropic.com/v1"


def test_local_provider_defaults_to_api():
    # 2026-12-15 起本地模型卡多了本机一边（套 DeepSeek Harness 当壳，见 test_local_card_harness_shell），新建时仍默认 API
    p = profiles.new_profile("local")
    assert p["mode"] == "api" and profiles.has_cli(p) and p["base_url"].startswith("http://127.0.0.1")


def test_provider_fills_official_api_and_cli():
    p = profiles.new_profile("codex")
    assert p["cli_command"].endswith("exec --skip-git-repo-check {prompt}") and "resume --last" in p["cli_continue_command"]
    assert p["base_url"] == "https://api.openai.com/v1"
    profiles.set_provider(p, "kimi")                    # 地址还是默认的 → 跟着换
    assert p["base_url"] == "https://api.moonshot.ai/v1"
    p["base_url"] = "https://my.proxy/v1"; profiles.set_provider(p, "grok")   # 用户自己填的 → 不动
    assert p["base_url"] == "https://my.proxy/v1"


def test_not_remembered_key_lives_only_in_memory(mem):
    pr = profiles.new_profile("custom"); pr["remember_key"] = False
    profiles.set_key(pr, "k1")
    assert profiles.get_key(pr) == "k1" and not mem.d
    profiles.clear_all_keys([pr])
    assert profiles.get_key(pr) == ""


def test_continue_command_replaces_whole_command():
    a = brain.build_cli_args("codex exec {prompt}", "hi", continuing=True, cont_command="codex exec resume --last {prompt}")
    assert a == ["codex", "exec", "resume", "--last", "hi"]
    assert brain.build_cli_args("grok -p {prompt}", "hi", "--continue", continuing=True) == ["grok", "-p", "hi", "--continue"]


def test_switch_publishes(mem):
    s = settings.load()
    extra = profiles.new_profile("local", "Strata"); s["profiles"].append(extra); settings.save(s)
    got = []
    bus.subscribe("agent.switched", lambda profile_id: got.append(profile_id))
    settings.set_active(extra["id"])
    assert got == [extra["id"]] and settings.active_profile()["name"] == "Strata"


def test_repair_stale_versioned_path(monkeypatch, tmp_path):
    exe = tmp_path / "codex.exe"; exe.write_bytes(b"")
    monkeypatch.setattr(profiles, "find_exe", lambda name: str(exe) if name == "codex" else name)
    pr = profiles.new_profile("codex"); pr["name"] = "Codex"
    pr["cli_command"] = r'C:\Program Files\WindowsApps\OpenAI.Codex_26.1201\codex.exe exec resume --last "{prompt}"'
    assert profiles.repair(pr)
    assert pr["cli_command"].startswith(str(exe)) and "resume --last" in pr["cli_continue_command"] and pr["name"] == "Codex"
    custom = dict(pr, provider="custom", cli_command="C:/nope/tool.exe {prompt}")
    assert not profiles.repair(custom)


def test_domestic_providers_api_only():
    for pid, host in (("deepseek", "api.deepseek.com"), ("doubao", "ark.cn-beijing.volces.com"),
                      ("glm", "open.bigmodel.cn"), ("minimax", "api.minimaxi.com")):
        p = profiles.new_profile(pid)
        assert p["mode"] == "api" and not profiles.has_cli(p) and host in p["base_url"] and p["name"]
        assert profiles._provider_of_url(p["base_url"]) == pid


def test_local_card_harness_shell(tmp_path, monkeypatch):
    """本地模型卡（如 Strata）：API 一边照旧；本机一边给它套上 DeepSeek Harness 当壳，走 ACP 时直接起它的 exe（不经 dsh.cmd），带上用户桌面版的设置。"""
    root = tmp_path / "deepseekharness"
    (root / "resources" / "runtime" / "cli" / "bin").mkdir(parents=True)
    (root / "resources" / "runtime" / "cli" / "bin" / "dsh.cmd").write_text("@echo off")
    (root / "DeepSeek Harness.exe").write_text("")
    home = tmp_path / "dsh_home"
    (home / "profiles" / "desktop").mkdir(parents=True)
    (home / "profiles" / "desktop" / "cordis.patch.yml").write_text("[]")
    monkeypatch.setenv("DSH_HOME", str(home))
    monkeypatch.setattr(profiles, "harness_root", lambda pid, cmd="": root if pid == "local" else None)
    p = profiles.new_profile("local")
    assert p["mode"] == "api" and profiles.has_cli(p) and "127.0.0.1" in p["base_url"]   # 新建默认 API
    p["mode"] = "cli"
    assert "dsh.cmd" in p["cli_command"] and "--profile headless" in p["cli_command"] and "cordis.patch.yml" in p["cli_command"]
    assert profiles.can_acp(p)
    cmd = profiles.acp_command(p)
    assert cmd.startswith(f'"{root / "DeepSeek Harness.exe"}"') and "--profile acp" in cmd and "cordis.patch.yml" in cmd
    assert "dsh.cmd" not in cmd                                   # 停止时要能杀到它本身
    assert profiles.acp_env(p, "") == {"ELECTRON_RUN_AS_NODE": "1"}
    api = dict(p, mode="api")
    assert not profiles.can_acp(api) and profiles.acp_env(api, "k") == {}
    # 没装桌面版：本机一边用不了
    monkeypatch.setattr(profiles, "harness_root", lambda pid, cmd="": None)
    q = profiles.new_profile("local")
    assert q["mode"] == "api" and profiles.acp_command(dict(q, mode="cli")) == ""
    # 旧档案（只有 API 时建的，命令行空着）：装了桌面版就补好
    monkeypatch.setattr(profiles, "harness_root", lambda pid, cmd="": root if pid == "local" else None)
    old = dict(q, cli_command="")
    assert profiles.repair(old) and "dsh.cmd" in old["cli_command"]
    # 跟着桌面版设置里选的模型（它的 ACP 模式自己不看这一项）；用户在桌宠右键菜单选过的优先
    assert profiles.acp_options(p) == {}
    (home / "profiles" / "desktop" / "cordis.patch.yml").write_text(
        "- id: agent-default-model\n  name: x\n  config:\n    provider: strataqwen435b\n    model: qwen4-35b-a3b-openuncensored-q4_k_m\n"
        "- id: locale\n  config:\n    preference: zh\n", encoding="utf-8")
    assert profiles.acp_options(p) == {"model": '["strataqwen435b","qwen4-35b-a3b-openuncensored-q4_k_m"]'}
    assert profiles.acp_options(dict(p, acp_options={"model": "mine"})) == {"model": "mine"}
    assert profiles.acp_options(dict(p, mode="api")) == {}


def test_more_providers():
    m = profiles.new_profile("mistral")
    assert m["mode"] == "cli" and m["cli_command"].endswith("--prompt {prompt}") and m["base_url"] == "https://api.mistral.ai/v1"
    for pid, url in (("openrouter", "https://openrouter.ai/api/v1"), ("groq", "https://api.groq.com/openai/v1"),
                     ("ollama", "http://localhost:11434/v1"), ("lmstudio", "http://localhost:1234/v1")):
        p = profiles.new_profile(pid)
        assert p["mode"] == "api" and p["base_url"] == url and profiles._provider_of_url(url) == pid
    assert profiles._provider_of_url("http://127.0.0.1:8081/v1") == "local"


def test_region_switch():
    q = profiles.new_profile("qwen")
    assert profiles.region_of(q) == "intl" and "dashscope-intl" in q["base_url"]
    profiles.set_region(q, "cn")
    assert q["base_url"] == "https://dashscope.aliyuncs.com/compatible-mode/v1" and profiles.region_of(q) == "cn"
    k = profiles.new_profile("kimi"); profiles.set_region(k, "cn")
    assert k["base_url"] == "https://api.moonshot.cn/v1"
    assert profiles._provider_of_url("https://api.moonshot.cn/v1") == "kimi"
    m = profiles.new_profile("minimax")
    assert profiles.region_of(m) == "cn"
    assert profiles.region_of(profiles.new_profile("deepseek")) == ""
    profiles.set_provider(q, "kimi")          # 换家：地址按新家的默认版重填
    assert q["base_url"] == "https://api.moonshot.ai/v1" and profiles.region_of(q) == "intl"


def test_region_glm_doubao():
    g = profiles.new_profile("glm"); assert profiles.region_of(g) == "cn"
    profiles.set_region(g, "intl"); assert g["base_url"] == "https://api.z.ai/api/paas/v4/"
    d = profiles.new_profile("doubao"); profiles.set_region(d, "intl")
    assert d["base_url"] == "https://ark.ap-southeast.bytepluses.com/api/v3"
    assert profiles._provider_of_url(d["base_url"]) == "doubao" and profiles._provider_of_url(g["base_url"]) == "glm"


def test_yandex_project(mem):
    s = settings.load()
    y = profiles.new_profile("yandex"); y.update(project="b1gabc", model="yandexgpt/latest")
    s["profiles"].append(y); s["active_profile"] = y["id"]; settings.save(s)
    b = settings.active_brain()
    assert b["base_url"] == "https://ai.api.cloud.yandex.net/v1" and b["project"] == "b1gabc"
    assert b["model"] == "gpt://b1gabc/yandexgpt/latest"
    assert "yandex" in profiles.FEATURED and "deepseek" in profiles.FEATURED and "mistral" in profiles.FEATURED


def test_dedupe_keeps_active_and_key(mem):
    a = profiles.new_profile("codex"); b = profiles.new_profile("codex"); c = profiles.new_profile("claude_code")
    profiles.set_key(a, "k-a")
    out, active, ch = profiles.dedupe([a, c, b], b["id"])
    assert ch and [x["provider"] for x in out] == ["codex", "claude_code"]
    assert active == b["id"] and out[0]["id"] == b["id"] and profiles.get_key(out[0]) == "k-a"
    out, active, ch = profiles.dedupe(out, active)
    assert not ch


def test_claude_api_side_acp(mem, monkeypatch, tmp_path):
    entry = tmp_path / "claude" / profiles.ACP_API["claude_code"]["entry"]; entry.parent.mkdir(parents=True); entry.write_text("")
    monkeypatch.setattr(profiles, "AGENTS_DIR", tmp_path)
    s = settings.load()
    c = profiles.new_profile("claude_code"); c.update(mode="api", model="claude-opus-5-5")
    s["profiles"] = [c]; s["active_profile"] = c["id"]; settings.save(s)
    profiles.set_key(c, "sk-test")
    b = settings.active_brain()
    assert b["mode"] == "acp" and str(entry) in b["acp_command"]
    assert b["acp_env"]["ANTHROPIC_API_KEY"] == "sk-test" and b["acp_env"]["ANTHROPIC_MODEL"] == "claude-opus-5-5"
    assert b["acp_env"]["DISABLE_TELEMETRY"] == "1"
    s = settings.load(); s["profiles"][0]["use_acp"] = False; settings.save(s)
    assert settings.active_brain()["mode"] == "openai"          # 关掉实时显示：回到普通接法
    monkeypatch.setattr(profiles, "AGENTS_DIR", tmp_path / "none")
    s = settings.load(); s["profiles"][0]["use_acp"] = True; settings.save(s)
    assert settings.active_brain()["mode"] == "openai"          # 小程序没装：也用普通接法


def test_set_avatar_char_and_file(mem, tmp_path):
    from PySide6.QtWidgets import QApplication
    from PySide6.QtGui import QImage
    QApplication.instance() or QApplication([])
    s = settings.load(); c = profiles.new_profile("grok"); s["profiles"] = [c]; s["active_profile"] = c["id"]; settings.save(s)
    got = []
    from cuddlepuff import bus
    bus.reset(); bus.subscribe("agents.changed", lambda: got.append(1))
    settings.set_avatar(c["id"], "char:c_niang")
    p = settings.load()["profiles"][0]
    assert p["avatar"] == "char:c_niang" and settings.avatar_path(p).endswith("icon.png") and got
    img = QImage(300, 200, QImage.Format_RGB32); img.fill(0xff8800); src = tmp_path / "me.png"; img.save(str(src))
    settings.set_avatar(c["id"], "file:" + str(src))
    p = settings.load()["profiles"][0]
    stored = settings.avatar_path(p)
    assert stored and stored != str(src) and QImage(stored).width() == 256    # 裁好另存一份
    src.unlink(); assert settings.avatar_path(settings.load()["profiles"][0]) == stored   # 原图删了也不丢
    settings.set_avatar(c["id"], "")
    assert settings.avatar_path(settings.load()["profiles"][0]) == ""


def test_codex_acp_asks_before_leaving_workspace():
    """Codex 走 ACP：用用户自己的 codex，默认工作区模式（出界先问用户）；档案可改。"""
    from cuddlepuff.settings import profiles as P
    p = P.new_profile("codex"); p.update(mode="cli", use_acp=True)
    env = P.acp_env(p, None)
    assert env["INITIAL_AGENT_MODE"] == "workspace-write" and "CODEX_PATH" in env
    p["agent_mode"] = "agent"
    assert P.acp_env(p, None)["INITIAL_AGENT_MODE"] == "agent"
    assert P.can_acp(dict(P.new_profile("qwen"), mode="cli")) and P.can_acp(dict(P.new_profile("mistral"), mode="cli"))
    g = P.new_profile("gemini")                             # 2026-12-15 用户定：Gemini 命令行（agy）、API 两边都有，新建默认 API
    assert P.has_cli(g) and g["mode"] == "api" and g["cli_command"].endswith("-p {prompt}")
    assert P.can_acp(dict(g, mode="cli")) and P.acp_command(dict(g, mode="cli", cli_command="agy -p {prompt}", use_acp=True)).endswith(" acp")


def test_why_unusable_gives_the_reason_shown_on_the_card(monkeypatch):
    """设置里的卡片变灰并写原因（2026-12-12 用户批准）：原因和侧边栏“能不能用”是同一套判断。"""
    from cuddlepuff.settings import profiles as P
    monkeypatch.setattr(P, "get_key", lambda p: "")
    monkeypatch.setattr(P, "program_of", lambda cmd: "")
    assert P.why_unusable({"provider": "deepseek", "mode": "cli"}) == "settings.card_no_cli"      # 没有命令行版的家
    assert P.why_unusable({"provider": "claude_code", "mode": "cli", "cli_command": "claude -p {prompt}"}) == "settings.card_no_program"
    assert P.why_unusable({"id": "a", "provider": "grok", "mode": "api", "base_url": ""}) == "settings.card_no_url"
    assert P.why_unusable({"id": "a", "provider": "grok", "mode": "api", "base_url": "https://api.x.ai/v1"}) == "settings.card_no_key"
    assert P.why_unusable({"id": "a", "provider": "custom", "mode": "api", "base_url": "http://127.0.0.1:8081/v1"}) == ""
    monkeypatch.setattr(P, "get_key", lambda p: "k")
    assert P.why_unusable({"id": "a", "provider": "grok", "mode": "api", "base_url": "https://api.x.ai/v1"}) == ""
    assert P.is_usable({"id": "a", "provider": "grok", "mode": "api", "base_url": "https://api.x.ai/v1"})
