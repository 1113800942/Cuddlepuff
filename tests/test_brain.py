import sys
from cuddlepuff import brain, bus


def test_cli_args_no_shell_and_prompt_substituted():
    a = brain.build_cli_args("claude -p {prompt}", "你好 世界; rm -rf /")
    assert a == ["claude", "-p", "你好 世界; rm -rf /"]


def test_cli_continue_only_after_first():
    assert brain.build_cli_args("claude -p {prompt}", "x", "--continue", continuing=True)[-1] == "--continue"
    assert "--continue" not in brain.build_cli_args("claude -p {prompt}", "x", "--continue", continuing=False)


def test_openai_body_with_history():
    b = {"system_prompt": "s", "model": "m", "continue_session": True}
    body, user = brain.build_openai_body(b, "q", "", [{"role": "user", "content": "old"}])
    assert [m["role"] for m in body["messages"]] == ["system", "user", "user"] and user["content"] == "q"


def test_ask_cli_with_fake_command_reaches_reply():
    bus.reset()
    got = []
    py = sys.executable.replace("\\\\", "/")
    s = {"brain": {"mode": "cli", "cli_command": f'"{py}" -c "import sys;print(sys.argv[1][::-1])" {{prompt}}',
                   "cli_continue": "", "continue_session": False}}
    import threading
    done = threading.Event()
    brain.start(lambda: s, lambda e, p: (got.append((e, p)), done.set()) if e == "brain.reply" else None)
    bus.publish("brain.ask", text="abc", image="", targets=[], turn_id="", speak=True, mode="work", lead="")
    assert done.wait(20)
    e, p = got[0]
    # 第一次问一家时前面带着【进度】规矩（2026-12-15 交接卡），假命令把整句倒过来：用户这句在最后，倒过来就在最前
    assert e == "brain.reply" and p["text"].startswith("cba") and p["ok"] and p["login_cmd"] == ""


def test_windows_path_backslashes_kept():
    a = brain._split(r"C:\Users\me\.grok\bin\grok.exe -p {prompt}")
    assert a[0] == r"C:\Users\me\.grok\bin\grok.exe"
    assert brain._split(r'"C:\Program Files\x\a.exe" -p {prompt}')[0] == r"C:\Program Files\x\a.exe"


def test_chat_url_adds_v1():
    assert brain.chat_url("http://127.0.0.1:8081") == "http://127.0.0.1:8081/v1/chat/completions"
    assert brain.chat_url("http://127.0.0.1:8081/v1/") == "http://127.0.0.1:8081/v1/chat/completions"
    assert brain.chat_url("https://openrouter.ai/api/v1") == "https://openrouter.ai/api/v1/chat/completions"


def test_not_logged_in_gives_login_cmd():
    import threading
    bus.reset(); got = []; done = threading.Event()
    py = sys.executable.replace("\\", "/")
    s = {"brain": {"mode": "cli", "cli_command": f'"{py}" -c "import sys;print(\'Not logged in · Please run /login\');sys.exit(1)" {{prompt}}',
                   "cli_continue": "", "continue_session": False}}
    brain.start(lambda: s, lambda e, p: (got.append(p), done.set()) if e == "brain.reply" else None)
    bus.publish("brain.ask", text="hi", image="", targets=[], turn_id="", speak=True, mode="work", lead="")
    assert done.wait(20)
    assert got[0]["ok"] is False and got[0]["login_cmd"]


def test_unquoted_path_with_spaces_is_rejoined(tmp_path):
    """用户粘贴的命令路径里有空格、没加引号或只有半边引号，也能找回真正的程序。"""
    from cuddlepuff import brain
    d = tmp_path / "Program Files" / "Codex App"; d.mkdir(parents=True)
    exe = d / "codex.exe"; exe.write_bytes(b"")
    cmd = f'{exe}" exec resume --last --skip-git-repo-check "{{prompt}}"'
    args = brain.build_cli_args(cmd, "hi")
    assert args == [str(exe), "exec", "resume", "--last", "--skip-git-repo-check", "hi"]


def test_openai_sends_project_header(monkeypatch):
    """要目录 ID 的家（Yandex）：请求头带 OpenAI-Project；别家不带。"""
    import io, json, urllib.request
    from cuddlepuff import brain
    seen = []
    class R(io.BytesIO):
        def __enter__(self): return self
        def __exit__(self, *a): pass
    def fake(req, timeout=0):
        seen.append(dict(req.header_items()))
        return R(json.dumps({"choices": [{"message": {"content": "hi"}}]}).encode())
    monkeypatch.setattr(urllib.request, "urlopen", fake)
    b = {"base_url": "https://ai.api.cloud.yandex.net/v1", "model": "gpt://f/yandexgpt/latest", "api_key": "k", "project": "f",
         "system_prompt": "", "continue_session": False}
    assert brain.ask_openai(b, "hello", None) == "hi"
    assert seen[0].get("Openai-project") == "f"
    brain.ask_openai(dict(b, project=""), "hello", None)
    assert "Openai-project" not in seen[1]


def _acp_settings(tmp_path):
    import sys
    from pathlib import Path
    agent = Path(__file__).with_name("fake_acp_agent.py")
    return {"brain": {"mode": "acp", "acp_command": f'"{sys.executable}" "{agent}"', "acp_env": {}, "continue_session": True}}


def _run_ask(s, text, image="", during=None, wait=20):
    import threading
    from cuddlepuff import brain, bus
    bus.reset()                       # 别让前面测试订阅的 brain.ask 也跟着答
    brain._seats.clear(); brain._log.clear()   # 从空对话开始：会话断了会补前文，别把前面测试的话补过来
    got, done = [], threading.Event()
    def post(e, p):
        got.append((e, p))
        if during:
            during(e, p)
        if e == "brain.reply":
            done.set()
    brain.start(lambda: s, post)
    bus.publish("brain.ask", text=text, image=image, targets=[], turn_id="", speak=True, mode="work", lead="")
    assert done.wait(wait)
    return got


def test_acp_streams_tools_and_reply(tmp_path):
    from cuddlepuff import brain
    try:
        got = _run_ask(_acp_settings(tmp_path), "hi")
        kinds = [e for e, _ in got]
        assert "brain.delta" in kinds and "brain.activity" in kinds
        assert any(p.get("title") == "List files" for e, p in got if e == "brain.activity")
        assert got[-1][1]["text"] == "Hello from fake (img=0)" and got[-1][1]["ok"]
    finally:
        brain.close_acp()


def test_acp_permission_and_image(tmp_path):
    from cuddlepuff import brain, bus
    img = tmp_path / "a.png"; img.write_bytes(b"\x89PNG\r\n\x1a\n")
    def during(e, p):
        if e == "brain.permission":
            assert [o["id"] for o in p["options"]] == ["ok", "no"] and p["title"] == "Delete x.txt"
            bus.publish("ui.permission_answer", request_id=p["request_id"], option_id="no")
    try:
        got = _run_ask(_acp_settings(tmp_path), "permission please", image=str(img), during=during)
        assert got[-1][1]["text"].startswith("perm=no") and "img=1" in got[-1][1]["text"]
    finally:
        brain.close_acp()


def test_acp_stop(tmp_path):
    from cuddlepuff import brain, bus
    seen = {"n": 0}
    def during(e, p):
        if e == "brain.delta":
            seen["n"] += 1
            if seen["n"] == 3:
                bus.publish("brain.stop")
    try:
        got = _run_ask(_acp_settings(tmp_path), "slow", during=during)
        reply = got[-1][1]["text"]
        assert reply.endswith("（已停止）") and seen["n"] < 60
    finally:
        brain.close_acp()


def test_group_discuss_both_answer_once():
    """群聊讨论模式：两家同时答，各带自己的 agent_id；答一次就停，不再自动来回（2026-12-15 改）。"""
    import sys, threading, time
    bus.reset()
    py = sys.executable
    def conf(aid=""):
        word = {"a": "ALPHA", "b": "BETA"}.get(aid, "X")
        code = f"print('{word}')"
        return {"brain": {"mode": "cli", "cli_command": f'"{py}" -c "{code}" {{prompt}}', "cli_continue": "",
                          "continue_session": False, "label": word}}
    got = []; lock = threading.Lock()
    def post(e, p):
        with lock:
            got.append((e, p))
    brain.start(conf, post)
    bus.publish("brain.ask", text="大家好", image="", targets=["a", "b"], turn_id="t1", speak=True, mode="discuss", lead="")
    time.sleep(5)
    replies = [p for e, p in got if e == "brain.reply"]
    assert sorted(p["text"] for p in replies) == ["ALPHA", "BETA"]
    assert {p["agent_id"] for p in replies} == {"a", "b"}
    assert all(p["turn_id"] == "t1" for p in replies)


def test_catchup_text_shortens_older():
    from cuddlepuff import i18n
    i18n.set_language("zh")
    es = [{"who": "user", "agent_id": "", "text": "x" * 300}] + [{"who": "Grok", "agent_id": "g", "text": f"m{i}"} for i in range(25)]
    out = brain.catchup_text(es, "Claude", ["Grok"])
    assert "Claude" in out and "m24" in out and "x" * 300 not in out and "（更早的" in out


def test_group_intro_even_with_nothing_to_catch_up():
    """群聊第一句：没有要补的旧消息，也要告诉每家“你是谁、在和谁群聊”（真机测试时 Grok、Claude 以为只有自己）。"""
    from cuddlepuff import i18n
    i18n.set_language("zh")
    out = brain.catchup_text([], "Grok", ["Claude", "Codex"])
    assert "Grok" in out and "Claude" in out and "群聊" in out
    assert brain.catchup_text([], "Grok", []) == ""


def test_model_options_from_acp_and_api(monkeypatch):
    """右键换模型：ACP 报上来的只要“模型 / 思考深度”的下拉项；API 向服务商要清单，当前用的排在里面。"""
    from types import SimpleNamespace as NS
    from cuddlepuff.brain import acp_link
    import cuddlepuff.brain as brain
    opts = acp_link.parse_options([
        NS(type="select", id="model", name="Model", category="model", current_value="opus",
           options=[NS(value="opus", name="Opus 5.5"), NS(value="sonnet", name="Sonnet 5.5")]),
        NS(type="select", id="effort", name="Reasoning", category="thought_level", current_value="high",
           options=[NS(options=[NS(value="low", name="Low"), NS(value="high", name="High")])]),
        NS(type="boolean", id="fast", name="Fast", category=None),
        NS(type="select", id="mode", name="Mode", category="mode", current_value="a", options=[NS(value="a", name="A")]),
    ])
    assert [o["id"] for o in opts] == ["model", "effort"]
    assert opts[1]["choices"] == [["low", "Low"], ["high", "High"]] and opts[0]["current"] == "opus"

    class R:
        def __init__(self, body): self.body = body
        def read(self): return self.body
        def __enter__(self): return self
        def __exit__(self, *a): return False
    seen = {}
    def fake(req, timeout=0):
        seen["url"] = req.full_url; return R(b'{"data":[{"id":"gpt-b"},{"id":"gpt-a"}]}')
    monkeypatch.setattr(brain.urllib.request, "urlopen", fake)
    assert brain.list_api_models({"base_url": "https://api.x.ai/v1", "api_key": "k"}) == [["gpt-a", "gpt-a"], ["gpt-b", "gpt-b"]]
    assert seen["url"] == "https://api.x.ai/v1/models"


def test_openai_stop_returns_at_once(monkeypatch):
    """API 接法（如 Gemini）在等回答时点停止：马上停下，不再干等对方回完；晚到的回答丢掉、不进多轮记录（2026-12-12 用户报）。"""
    import threading, time, urllib.request
    from cuddlepuff import brain
    def slow(req, timeout=None):
        time.sleep(3)
        raise AssertionError("should have been abandoned")
    monkeypatch.setattr(urllib.request, "urlopen", slow)
    st = brain.Seat("g")
    st.history = []
    out = {}
    b = {"base_url": "http://127.0.0.1:9/v1", "model": "m", "api_key": "", "continue_session": True}
    th = threading.Thread(target=lambda: out.setdefault("r", brain.ask_openai(b, "hi", "", st)))
    t0 = time.time(); th.start(); time.sleep(0.3); st.stop(); th.join(2)
    assert not th.is_alive() and out["r"] == "" and time.time() - t0 < 1.5
    assert st.history == []


def test_empty_model_uses_recommended_or_provider_list(monkeypatch):
    """模型留空（用户 2026-12-12 定）：有推荐模型就用推荐的；没有就问这家要清单，挑第一个能聊天的；都没有就报清楚的错，不再发 "default"。"""
    import pytest
    from cuddlepuff import brain
    assert brain.resolve_model({"model": "mine", "default_model": "rec"}) == "mine"
    assert brain.resolve_model({"model": "", "default_model": "rec"}) == "rec"
    monkeypatch.setattr(brain, "list_api_models", lambda b, limit=80, keep_order=False:
                        [["text-embedding-x", ""], ["tts-1", ""], ["deepseek-chat", ""], ["deepseek-reasoner", ""]])
    brain._auto_models.clear()
    assert brain.resolve_model({"model": "", "base_url": "https://x/v1", "api_key": "k"}) == "deepseek-chat"
    monkeypatch.setattr(brain, "list_api_models", lambda b, limit=80, keep_order=False: [])
    brain._auto_models.clear()
    with pytest.raises(RuntimeError):
        brain.resolve_model({"model": "", "base_url": "https://y/v1", "api_key": "k"})


def test_brain_for_passes_recommended_model():
    """settings 把这一家的推荐模型交给 brain（Gemini 用 gemini-3.8-flash）。"""
    from cuddlepuff.settings import profiles
    assert profiles.PROVIDERS["gemini"]["model"] == "gemini-3.8-flash"
    assert profiles.PROVIDERS["deepseek"].get("model", "") == ""      # 没写的家：留空时问清单
