"""防空转（2026-12-15）：ACP 的 AI 同一种操作失败 3 次、或换着花样一共失败 6 次，桌宠叫它停下这一轮；中间有工具成功就重新计。"""
import asyncio
from cuddlepuff.brain.acp_link import AcpLink, SAME_FAIL_LIMIT, ANY_FAIL_LIMIT, HARD_FAIL_LIMIT


def _link():
    events = []
    link = AcpLink(["none"], lambda e, p: events.append((e, p)))
    link.cancelled = 0
    async def fake_cancel():
        link.cancelled += 1
    link._cancel = fake_cancel
    clock = {"t": 0.0}
    def now():                       # 每次失败隔 1 秒：AI 看到结果后又试了一次
        clock["t"] += link.step; return clock["t"]
    link.step = 1.0; link._now = now
    return link, events


def _feed(link, calls):
    async def go():
        for cid, title, st in calls:
            link._tool_result(cid, title, st)
        await asyncio.sleep(0.01)
    asyncio.run_coroutine_threadsafe(go(), link.loop).result(5)


def test_same_step_failing_stops():
    link, events = _link()
    _feed(link, [(f"c{i}", "Write perm_test.txt", "failed") for i in range(SAME_FAIL_LIMIT)])
    assert link.loop_tripped and link.cancelled == 1
    assert events[-1][1]["status"] == "failed"
    _feed(link, [("c9", "Write perm_test.txt", "failed")])          # 停过就不再重复叫停
    assert link.cancelled == 1
    link.close()


def test_varied_failures_stop_and_success_resets():
    link, _ = _link()
    calls = [(f"a{i}", f"step {i % 2}", "failed") for i in range(2)] + [("ok", "read", "completed")]
    _feed(link, calls)
    assert not link.loop_tripped                                     # 成功一次就重新计
    _feed(link, [(f"b{i}", f"step {i}", "failed") for i in range(ANY_FAIL_LIMIT)])
    assert link.loop_tripped and link.cancelled == 1
    link.close()


def test_title_from_first_call_is_used_for_updates():
    link, _ = _link()
    calls = []
    for i in range(SAME_FAIL_LIMIT):                                 # 开始时有标题，失败的更新里没有标题
        calls += [(f"x{i}", "Write a.txt", "in_progress"), (f"x{i}", "", "failed")]
    _feed(link, calls)
    assert link.loop_tripped
    link.close()


def test_one_batch_counts_once_but_endless_fast_failures_stop():
    """一口气发出的五个操作一起失败，只算一次（2026-12-15：Strata 一次开五个技能被叫停）；真的飞快空转仍会停。"""
    link, _ = _link(); link.step = 0.005
    _feed(link, [(f"s{i}", "skill", "failed") for i in range(5)])
    assert not link.loop_tripped
    _feed(link, [(f"t{i}", "skill", "failed") for i in range(HARD_FAIL_LIMIT)])
    assert link.loop_tripped and link.cancelled == 1
    link.close()
