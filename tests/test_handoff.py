"""交接卡（2026-12-15 用户）：AI 中途额度用完换人，新来的一进来就知道做到哪了。"""
import threading, time
from cuddlepuff import brain, i18n
from cuddlepuff.brain import handoff


def test_progress_line_any_language():
    i18n.set_language("zh")
    assert handoff.progress_of("改好了\n【进度】测试跑完 → 合成 skill") == "测试跑完 → 合成 skill"
    assert handoff.progress_of("done\n**[Progress]** ran tests → build the skill") == "ran tests → build the skill"
    assert handoff.progress_of("只是聊天") == ""
    assert handoff.progress_of("【进度】一 → 二\n后来\n【进度】三 → 四") == "三 → 四"     # 取最后一条


def test_card_has_time_progress_actions(tmp_path):
    i18n.set_language("zh")
    ts = time.mktime((2026, 12, 15, 14, 30, 0, 0, 0, -1))
    log = [{"who": "user", "text": "把 skill 跑完", "time": ts},
           {"who": "Claude", "agent_id": "c", "text": "跑了一半\n【进度】第 1 段跑完 → 跑最后 30 秒", "time": ts,
            "tools": ["write: E:\\x\\run.py", "pwsh: python run.py"]}]
    card = handoff.build(log, "用户")
    assert "12-15 14:30" in card and "第 1 段跑完 → 跑最后 30 秒" in card and "run.py" in card and "把 skill 跑完" in card
    assert handoff.build([{"who": "user", "text": "你好", "time": ts}], "用户") == ""       # 还没人干活：不用交接
    f = handoff.write(str(tmp_path), card)
    assert f and open(f, encoding="utf-8").read().startswith(card)


def test_new_ai_gets_card_when_joining(monkeypatch, tmp_path):
    """Claude 干了一半（额度用完），勾上 Grok：Grok 收到的第一句里先有交接卡和【进度】规矩；Claude 再问就不重复给。"""
    i18n.set_language("zh")
    from cuddlepuff import bus, contracts
    bus.reset(); brain._seats.clear(); brain._log.clear()
    seen = {}
    def fake_ask(b, st, text, image, post):
        seen.setdefault(st.agent_id, []).append(text)
        st.tools = ["write: E:\\x\\run.py"] if st.agent_id == "c" else []
        return ("做了一半\n【进度】第 1 段跑完 → 跑最后 30 秒" if st.agent_id == "c" else "收到"), True, ""
    monkeypatch.setattr(brain, "ask_one", fake_ask)
    conf = lambda aid: {"brain": {"label": {"c": "Claude", "g": "Grok"}[aid], "workdir": str(tmp_path)}}
    done = threading.Event(); replies = []; tools_ev = []
    def post(e, p):
        contracts.check(e, p)                                                 # 事件格式（含新加的 tools）对得上
        if e == "brain.tools":
            tools_ev.append(p)
        if e == "brain.reply":
            replies.append(p); done.set()
    brain.start(conf, post)
    from cuddlepuff import bus
    bus.publish("brain.ask", text="把 skill 跑完", image="", targets=["c"], turn_id="t1", speak=False, mode="work", lead="")
    assert done.wait(5); done.clear()
    assert "【进度】" in seen["c"][0] and "交接卡" not in seen["c"][0]          # 第一次：只有规矩，还没什么可交接
    assert tools_ev[-1]["tools"] == ["write: E:\\x\\run.py"] and tools_ev[-1]["turn_id"] == "t1"
    assert (tmp_path / "handoff.md").is_file()
    bus.publish("brain.ask", text="继续", image="", targets=["g"], turn_id="t2", speak=False, mode="work", lead="")
    assert done.wait(5); done.clear()
    g = seen["g"][0]
    assert "交接卡" in g and "第 1 段跑完 → 跑最后 30 秒" in g and "run.py" in g and g.rstrip().endswith("继续")
    bus.publish("brain.ask", text="再来", image="", targets=["c"], turn_id="t3", speak=False, mode="work", lead="")
    assert done.wait(5)
    assert "交接卡" not in seen["c"][-1]                                        # 一直在场的不重复给
