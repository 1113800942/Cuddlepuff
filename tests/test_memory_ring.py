"""头像外圈＝记忆进度（2026-12-16）：数字来自 AI 自己报的用量；100＝再说就答不出来；清空后归零；只有本地模型有圈。"""
import sys
from pathlib import Path
from cuddlepuff import brain, bus
from cuddlepuff.brain.acp_link import memory_percent
from test_queue import _start, _ask, _wait


def test_percent_full_means_really_full():
    assert memory_percent(0, 131072) == 0 and memory_percent(5, 0) == 0
    assert memory_percent(49152, 131072) == 50
    assert memory_percent(99136, 131072) == 100 and memory_percent(131072, 131072) == 100      # 昨晚就是 99136 卡死的


def test_reported_by_acp_and_zero_after_clear(tmp_path):
    agent = Path(__file__).with_name("fake_acp_agent.py")
    _start(tmp_path, "")
    got = []
    bus.reset()
    b = {"mode": "acp", "acp_command": f'"{sys.executable}" "{agent}"', "acp_env": {}, "continue_session": True, "label": "S", "workdir": str(tmp_path)}
    brain.start(lambda aid="": {"brain": b}, lambda e, p: got.append((e, p)))
    mem = lambda: [p["percent"] for e, p in got if e == "brain.memory" and p["agent_id"] == "c"]
    try:
        _ask("usage", "t1"); assert _wait(lambda: any(e == "brain.reply" for e, _ in got)) and _wait(lambda: mem()[-1:] == [50])
        bus.publish("ui.clear_memory", agent_id="c")
        assert _wait(lambda: mem()[-1] == 0)
    finally:
        brain.close_acp()


def test_ring_only_on_local_and_follows_numbers(tmp_path):
    from PySide6.QtWidgets import QApplication
    from cuddlepuff import chat
    from cuddlepuff.chat import ring
    app = QApplication.instance() or QApplication([])
    bus.reset()
    w = chat.create(tmp_path, agents=lambda: [{"id": "x", "name": "X", "label": "X"}, {"id": "s", "name": "S", "label": "S", "local": True}],
                    default_target=lambda: "x")
    w.refresh_rail()
    assert list(w.rings) == ["s"]
    bus.publish("brain.memory", percent=83, agent_id="s", turn_id="")
    r, btn, _ = w.rings["s"]
    assert r.percent == 83 and "83" in btn.toolTip()
    w.refresh_rail()                                            # 左栏重画后数字还在
    assert w.rings["s"][0].percent == 83
    bus.publish("brain.memory", percent=20, agent_id="x", turn_id="")      # 没有圈的家：不出错
    assert [ring.color_of(n) for n in (0, 79, 80, 94, 95, 100)] == [ring.OK] * 2 + [ring.WARN] * 2 + [ring.FULL] * 2
