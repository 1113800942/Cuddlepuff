"""用户的话马上送进去：不排队、不打断（2026-12-15 定）。能中途收话的直接送进正在跑的那一次；不支持的只停它这一步、同一段会话接着做；别家不受影响；停止＝总开关。"""
import sys, threading, time
from cuddlepuff import brain, bus


def _wait(cond, sec=15):
    end = time.time() + sec
    while time.time() < end:
        if cond():
            return True
        time.sleep(0.02)
    return False


def _start(tmp_path, code, **extra):
    """假命令行 AI（真子进程）：把收到的参数记进 asked.txt。"""
    bus.reset(); brain._seats.clear(); brain._log.clear(); brain._state.pop("carry", None); brain._state.pop("pending", None); brain._state.pop("cut", None); brain._state["unanswered"] = []
    (tmp_path / "skills" / "dance").mkdir(parents=True)
    (tmp_path / "skills" / "dance" / "SKILL.md").write_text("---\nname: dance\ndescription: d\n---\nx", encoding="utf-8")
    f = tmp_path / "fake.py"; log = tmp_path / "asked.txt"
    f.write_text("import sys,time\nopen(r'%s','a',encoding='utf-8').write(repr(sys.argv[1:])+'\\n')\n%s" % (log, code), encoding="utf-8")
    got = []
    b = {"mode": "cli", "cli_command": f'"{sys.executable}" "{f}" {{prompt}}', "cli_continue": "--continue", "continue_session": True,
         "workdir": str(tmp_path), "skills_on": ["dance"], "label": "Claude"}
    b.update(extra)
    brain.start(lambda aid="": {"brain": b}, lambda e, p: got.append((e, p)))
    asked = lambda: [eval(x) for x in log.read_text(encoding="utf-8").splitlines()] if log.exists() else []
    replies = lambda: [p for e, p in got if e == "brain.reply"]
    return asked, replies


def _ask(text, turn):
    bus.publish("brain.ask", text=text, image="", targets=["c"], turn_id=turn, speak=False, mode="work", lead="")


def test_new_message_interrupts_at_once_and_nothing_is_lost(tmp_path):
    asked, replies = _start(tmp_path, "time.sleep(0 if 'SECOND' in sys.argv[1] else 30); print('done')")
    _ask("FIRST 9:16 vertical", "t1")
    assert _wait(lambda: len(asked()) == 1)
    t0 = time.time(); _ask("SECOND", "t2")
    assert _wait(lambda: len(replies()) == 2) and time.time() - t0 < 5           # 马上打断、马上答
    r = {p["turn_id"]: p for p in replies()}
    assert r["t1"]["ok"] and r["t1"]["text"] == "（已停止）" and r["t2"]["text"] == "done"   # 停掉的不显示成出错
    again = asked()[1]
    assert "9:16 vertical" in again[0] and str(tmp_path / "skills" / "dance" / "SKILL.md") in again[0]   # 要求和技能重新交
    assert "被用户这句新话切断" in again[0] and again[0].splitlines()[-1] == "SECOND"
    _ask("THIRD", "t3")
    assert _wait(lambda: len(replies()) >= 3 or len(asked()) == 3)
    assert "--continue" in asked()[2] and "9:16 vertical" not in asked()[2][0]   # 答过了就不再重复


def test_three_messages_in_a_row_last_one_wins_with_all_texts(tmp_path):
    asked, replies = _start(tmp_path, "time.sleep(0 if 'THIRD' in sys.argv[1] else 30); print('done')")
    _ask("FIRST", "t1"); _ask("SECOND", "t2"); _ask("THIRD", "t3")
    assert _wait(lambda: any(p["turn_id"] == "t3" and p["text"] == "done" for p in replies()))
    last = asked()[-1][0]
    assert all(w in last for w in ("FIRST", "SECOND", "THIRD", "SKILL.md"))
    assert not any(not p["ok"] for p in replies())


def _team(tmp_path, code):
    """两家：Alpha 领头、Beta 干活（都是假命令行）。返回 (收到的话, 回复, 发一句)。"""
    asked, _ = _start(tmp_path, "")
    f = tmp_path / "fake.py"; f.write_text(f.read_text(encoding="utf-8") + "\nq = sys.argv[1]; me = sys.argv[-1]\n" + code, encoding="utf-8")
    def conf(aid=""):
        return {"brain": {"mode": "cli", "cli_command": f'"{sys.executable}" "{f}" {{prompt}} {aid}', "cli_continue": "", "continue_session": True,
                          "workdir": str(tmp_path), "label": {"a": "Alpha", "b": "Beta Big-4b"}.get(aid, "X")}}
    got = []
    bus.reset(); brain._seats.clear(); brain._log.clear()
    brain.start(conf, lambda e, p: got.append((e, p)))
    ask = lambda text, turn, mode="work": bus.publish("brain.ask", text=text, image="", targets=["a", "b"], turn_id=turn, speak=False, mode=mode, lead="a")
    return asked, (lambda: [p for e, p in got if e == "brain.reply"]), ask


TEAM = """
if me == 'b': time.sleep(3); print('B-DONE')
elif 'B-DONE' in q: print('SUMMARY')
elif 'HALTB' in q: print('ok\\n@Beta Big-4b: stop now')
elif 'GO' in q: print('@Beta Big-4b: do it')
else: print('HI')
"""


def test_idle_lead_answers_and_teammate_keeps_working(tmp_path):
    asked, replies, ask = _team(tmp_path, TEAM)
    ask("GO", "t1")
    assert _wait(lambda: any(a[-1] == "b" for a in asked()))
    t0 = time.time(); ask("what time is it", "t2")
    assert _wait(lambda: any(p["turn_id"] == "t2" for p in replies())) and time.time() - t0 < 2.5      # 领头马上答
    q = [a[0] for a in asked() if "what time" in a[0]][0]
    assert "Beta Big-4b 还在干活，没有停" in q                                      # 领头知道队友还在忙
    assert _wait(lambda: any(p["text"] == "SUMMARY" for p in replies()))          # 队友没被停，做完照样交回、汇总
    assert [p["text"] for p in replies() if p["agent_id"] == "b"] == ["B-DONE"]


def test_lead_can_stop_a_busy_teammate(tmp_path):
    asked, replies, ask = _team(tmp_path, TEAM)
    ask("GO", "t1")
    assert _wait(lambda: any(a[-1] == "b" for a in asked()))
    ask("HALTB", "t2")
    assert _wait(lambda: any(p["agent_id"] == "b" and p["text"] == "（已停止）" for p in replies()), 2.9)
    assert _wait(lambda: any(a[-1] == "b" and "stop now" in a[0] for a in asked()))


def test_at_one_only_that_one_gets_it(tmp_path):
    asked, replies, ask = _team(tmp_path, "time.sleep(0.2); print('HI ' + me)")
    for mode in ("work", "discuss"):
        n = len(asked()); ask("@Beta 你来看", "t" + mode, mode)
        assert _wait(lambda: any(p["turn_id"] == "t" + mode for p in replies()))
        time.sleep(0.5)
        assert [a[-1] for a in asked()[n:]] == ["b"]


def test_typing_stop_and_stop_button_stop_everyone(tmp_path):
    asked, replies, ask = _team(tmp_path, "time.sleep(30)")
    ask("讨论", "t1", "discuss")
    assert _wait(lambda: len(brain._seats) == 2 and all(st.proc for st in brain._seats.values()))
    time.sleep(0.5); n = len(asked())
    ask("停！", "t2", "discuss")
    assert _wait(lambda: len(replies()) == 2)
    assert {p["agent_id"] for p in replies()} == {"a", "b"} and all(p["text"] == "（已停止）" for p in replies())
    time.sleep(0.5); assert len(asked()) == n                                  # “停”本身不再花一次回答


def test_only_stop_words():
    from cuddlepuff.brain.teamwork import only_stop
    w = "停|停下|stop"
    assert all(only_stop(x, w) for x in ("停", " 停下！！", "Stop.", "停。"))
    assert not any(only_stop(x, w) for x in ("别停", "为什么停了", "stop running comfyui", "", "停下来看看"))


LIVE = r"""
import sys, json, time, threading, queue
out = lambda **k: (sys.stdout.write(json.dumps(k) + "\n"), sys.stdout.flush())
say = lambda s: out(type="assistant", message={"content": [{"type": "text", "text": s}]})
box = queue.Queue()
def rd():
    for l in sys.stdin: box.put(json.loads(l)["message"]["content"][0]["text"])
    box.put(None)
threading.Thread(target=rd, daemon=True).start()
open(sys.argv[1], "a", encoding="utf-8").write(repr(sys.argv[2:]) + "\n")
out(type="system", subtype="init")
q = box.get(); out(type="user", isReplay=True, message={"content": q})
if "BG" in q:
    out(type="system", subtype="background_tasks_changed", tasks=[1]); say("rendering"); out(type="result", result="rendering", is_error=False)
if "LOGIN" in q:
    out(type="result", result="Invalid API key · Please run /login", is_error=True); sys.exit(1)
for i in range(20):
    time.sleep(0.1)
    while not box.empty():
        m = box.get()
        if m is None: break
        out(type="user", isReplay=True, message={"content": m}); say("ANSWER " + m.splitlines()[-1])
        if "BG" in q: out(type="result", result="ANSWER", is_error=False)
if "BG" in q: out(type="system", subtype="background_tasks_changed", tasks=[])
say("WORK DONE"); out(type="result", result="WORK DONE", is_error=False)
for m in iter(box.get, None):                 # 收尾那一刻又进来的
    out(type="user", isReplay=True, message={"content": m}); say("LATE " + m.splitlines()[-1]); out(type="result", result="LATE", is_error=False)
"""


def _live(tmp_path, monkeypatch):
    from pathlib import Path
    from cuddlepuff.brain import cli_live
    monkeypatch.setattr(cli_live, "PROGRAMS", (Path(sys.executable).stem.lower(),))
    f = tmp_path / "live.py"; f.write_text(LIVE, encoding="utf-8")
    return _start(tmp_path, "", cli_command=f'"{sys.executable}" "{f}" "{tmp_path / "asked.txt"}" -p {{prompt}}')


def test_claude_reads_message_midway_without_stopping(tmp_path, monkeypatch):
    asked, replies = _live(tmp_path, monkeypatch)
    _ask("WRITE PLAN", "t1")
    assert _wait(lambda: len(asked()) == 1); time.sleep(0.5)
    _ask("what is 1+1", "t2")
    assert _wait(lambda: any(p["turn_id"] == "t2" for p in replies()))
    r = {p["turn_id"]: p["text"] for p in replies()}
    assert len(asked()) == 1                                                   # 还是那一次在跑，没杀掉重开
    assert r["t1"] == "" and r["t2"] == "ANSWER what is 1+1\n\nWORK DONE"       # 回答写在这句话下面，原来的活也做完了
    assert [e["text"] for e in brain._log if e["who"] == "user"] == ["WRITE PLAN", "what is 1+1"]
    _ask("NEXT", "t3")
    assert _wait(lambda: len(asked()) == 2) and "--continue" in asked()[1]


def test_message_while_waiting_for_background_render(tmp_path, monkeypatch):
    asked, replies = _live(tmp_path, monkeypatch)
    got = []; bus.subscribe("brain.stop", lambda: got.append(1))
    _ask("BG render", "t1")
    assert _wait(lambda: len(asked()) == 1); time.sleep(0.6)
    _ask("hello", "t2")
    assert _wait(lambda: len(replies()) == 2)
    r = {p["turn_id"]: p["text"] for p in replies()}
    assert r["t1"] == "rendering" and r["t2"] == "ANSWER hello\n\nWORK DONE" and len(asked()) == 1 and not got


def test_live_stop_and_login_error(tmp_path, monkeypatch):
    asked, replies = _live(tmp_path, monkeypatch)
    _ask("WORK", "t1"); assert _wait(lambda: len(asked()) == 1); time.sleep(0.3)
    bus.publish("brain.stop")
    assert _wait(lambda: len(replies()) == 1, 1.5) and replies()[0]["text"] == "（已停止）"
    _ask("LOGIN", "t0")
    assert _wait(lambda: len(replies()) == 2) and not replies()[1]["ok"] and replies()[1]["login_cmd"]


def test_live_args_only_for_plain_claude():
    from cuddlepuff.brain.cli_live import live_args, HOLE
    assert live_args(["C:/x/claude.exe", "-p", HOLE, "--continue"])[:3] == ["C:/x/claude.exe", "-p", "--continue"]
    assert live_args(["grok", "-p", HOLE]) is None and live_args(["claude", "-p", HOLE, "--output-format", "json"]) is None


def test_stop_then_next_message_gets_everything_again(tmp_path):
    asked, replies = _start(tmp_path, "time.sleep(0 if 'SECOND' in sys.argv[1] else 30); print('done')")
    _ask("FIRST 9:16 vertical", "t1")
    assert _wait(lambda: len(asked()) == 1)
    bus.publish("brain.stop")
    assert _wait(lambda: len(replies()) == 1) and replies()[0]["text"] == "（已停止）"
    time.sleep(0.5); assert len(asked()) == 1                                  # 停了就是停了，不会自己再跑
    _ask("SECOND", "t2")
    assert _wait(lambda: len(replies()) == 2)
    assert "9:16 vertical" in asked()[1][0] and "SKILL.md" in asked()[1][0]


def test_cli_without_resume_gets_skills_every_time(tmp_path):
    asked, replies = _start(tmp_path, "print('done')", cli_continue="")
    _ask("FIRST", "t1")
    assert _wait(lambda: len(replies()) == 1)
    _ask("SECOND", "t2")
    assert _wait(lambda: len(replies()) == 2)
    assert all(str(tmp_path / "skills" / "dance" / "SKILL.md") in a[0] for a in asked())


def test_switching_chat_stops_and_carries_nothing_over(tmp_path):
    asked, replies = _start(tmp_path, "time.sleep(0 if 'NEW' in sys.argv[1] else 30); print('done')")
    _ask("FIRST", "t1")
    assert _wait(lambda: len(asked()) == 1)
    bus.publish("chat.switched", history=[])
    _ask("NEW", "t3")
    assert _wait(lambda: any(p["turn_id"] == "t3" and p["text"] == "done" for p in replies()))
    assert "FIRST" not in asked()[-1][0] and [e["text"] for e in brain._log] == ["NEW", "done"]
