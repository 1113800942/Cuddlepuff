"""清空一家的记忆（2026-12-16）：只清点的那一家，忙着就先停；下一句从新会话开始，重新拿到群规和技能；别家不受影响。"""
import sys, time
from cuddlepuff import brain, bus, i18n
from test_queue import _start, _ask, _wait, _team


def test_clears_only_that_one_and_rules_come_again(tmp_path):
    (tmp_path / "GROUP_RULES.md").write_text("RULE-X", encoding="utf-8")
    asked, replies = _start(tmp_path, "print('ok')")
    _ask("SECRET-ONE", "t1"); assert _wait(lambda: len(replies()) == 1)
    other = brain.seat("other"); other.cli_started = True; other.seen = 5
    bus.publish("ui.clear_memory", agent_id="c")
    assert _wait(lambda: not brain.seat("c").cli_started)
    assert other.cli_started and other.seen == 5                                  # 别家不动
    assert [e["text"] for e in brain._log] == ["SECRET-ONE", "ok"]                # 聊天记录还在
    _ask("NEXT", "t2"); assert _wait(lambda: len(replies()) == 2)
    a = asked()[1]
    assert "--continue" not in a and "RULE-X" in a[0] and "SKILL.md" in a[0] and "接着做" not in a[0].splitlines()[-1]
    _ask("THIRD", "t3"); assert _wait(lambda: len(replies()) == 3) and "--continue" in asked()[2]


def test_busy_one_is_stopped_first_others_keep_working(tmp_path):
    i18n.set_language("zh")
    asked, replies, ask = _team(tmp_path, "time.sleep(30 if me == 'b' else 2); print('A-DONE')")
    ask("讨论", "t1", "discuss")
    assert _wait(lambda: len(brain._seats) == 2 and all(s.proc for s in brain._seats.values()))
    bus.publish("ui.clear_memory", agent_id="b")
    assert _wait(lambda: len(replies()) == 2)
    assert {p["agent_id"]: p["text"] for p in replies()} == {"a": "A-DONE", "b": "（已停止）"}
    b = brain.seat("b")
    assert _wait(lambda: b.seen == 0 and not b.unanswered and not b.cut)


def test_acp_keeps_process_but_opens_new_session(tmp_path):
    from pathlib import Path
    agent = Path(__file__).with_name("fake_acp_agent.py")
    asked, replies = _start(tmp_path, "", mode="acp", acp_command=f'"{sys.executable}" "{agent}"', acp_env={})
    try:
        _ask("hi", "t1"); assert _wait(lambda: len(replies()) == 1)
        st = brain.seat("c"); link, old, pid = st.link, st.link.session_id, st.link.proc.pid
        bus.publish("ui.clear_memory", agent_id="c")
        assert _wait(lambda: st.link.session_id is None)
        _ask("again", "t2"); assert _wait(lambda: len(replies()) == 2) and replies()[1]["ok"]
        assert st.link is link and link.proc.pid == pid and link.session_id not in (None, old)
    finally:
        brain.close_acp()
