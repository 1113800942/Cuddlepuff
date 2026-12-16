"""群聊两种模式（2026-12-15）：讨论＝各家独立答一次；执行＝只问领头，@ 派活，交回后领头汇总；对比＝点了才做。"""
import sys, threading, time
from cuddlepuff import bus, brain
from cuddlepuff.brain import teamwork


def test_parse_dispatch_blocks_and_unknown_names():
    names = {"c": "Codex", "s": "Strata", "cl": "Claude"}
    text = "我先看了一下。\n@Codex：改 a.py\n目标：修好\n@Strata: 审核 E:\\x\\out.md\n@Nobody: 不算\n收尾"
    tasks = teamwork.parse_dispatch(text, names)
    assert tasks[0][0] == "c" and "改 a.py" in tasks[0][1] and "目标：修好" in tasks[0][1]
    assert tasks[1][0] == "s" and "out.md" in tasks[1][1]
    assert len(tasks) == 2 and "Nobody" in tasks[1][1]                      # 不认识的名字只是上一张单子的续行
    assert teamwork.parse_dispatch("没有派活", names) == []
    assert teamwork.parse_dispatch("提到 @Codex 在句中不算", names) == []


def test_pick_lead_and_last_answers():
    assert teamwork.pick_lead(["a", "b"], "b") == "b"
    assert teamwork.pick_lead(["a", "b"], "z") == "a"
    log = [{"who": "user", "text": "q1"}, {"who": "A", "text": "old"},
           {"who": "user", "text": "q2"}, {"who": "A", "text": "pa"}, {"who": "B", "text": "pb"},
           {"who": "user", "text": "对比"}]
    assert [e["text"] for e in teamwork.last_answers(log)] == ["pa", "pb"]


def _fake(words):
    """假的命令行 AI：按 agent 回固定字；能把收到的问题记下来。"""
    py = sys.executable
    seen = {}
    def conf(aid=""):
        word = words.get(aid, "X")
        code = ("import sys,pathlib;q=sys.argv[1];"
                f"pathlib.Path(r'{_fake.dir}').joinpath('{aid or 'x'}.txt').open('a',encoding='utf-8').write(q+'\\n=====\\n');"
                f"print({word!r})")
        return {"brain": {"mode": "cli", "cli_command": f'"{py}" -c "{code}" {{prompt}}', "cli_continue": "",
                          "continue_session": False, "label": f"{aid.upper()} · CLI · m"}}
    return conf


def _run(tmp_path, words, **ask):
    _fake.dir = str(tmp_path)
    bus.reset()
    got = []; lock = threading.Lock()
    def post(e, p):
        with lock:
            got.append((e, p))
    brain.start(_fake(words), post)
    bus.publish("brain.ask", text="题目", image="", turn_id="t1", speak=True, **ask)
    time.sleep(8)
    return [p for e, p in got if e == "brain.reply"]


def _asked(tmp_path, aid):
    f = tmp_path / f"{aid}.txt"
    return f.read_text(encoding="utf-8") if f.exists() else ""


def test_discuss_simultaneous_then_only_last_round_attached(tmp_path):
    from cuddlepuff import i18n
    i18n.set_language("zh")
    _fake.dir = str(tmp_path)
    bus.reset()
    got = []
    brain.start(_fake({"a": "1. ALPHA", "b": "1. BETA"}), lambda e, p: got.append((e, p)))
    for n, q in enumerate(["第一问", "第二问", "第三问"]):
        bus.publish("brain.ask", text=q, image="", targets=["a", "b"], turn_id=f"t{n}", speak=True, mode="discuss", lead="a")
        time.sleep(4)
    replies = [p for e, p in got if e == "brain.reply"]
    assert len(replies) == 6                                                   # 每问各答一次，不自动来回
    qa = _asked(tmp_path, "a").split("=====")
    assert "BETA" not in qa[0] and "编号要点" in qa[0]                          # 第一轮同时发，看不到别人
    assert "BETA" in qa[1] and "核对原文件" in qa[1]                            # 第二轮附上一轮别家的
    assert qa[2].count("BETA") == 1 and "ALPHA" not in qa[2]                   # 只附上一轮，不从头附，不附自己的


def test_addressed_and_words():
    names = {"g": "Grok", "c": "Claude"}
    assert teamwork.addressed("Grok 你看看这个", names, "c", "领头") == "g"
    assert teamwork.addressed("@claude: 写计划", names, "g", "领头") == "c"
    assert teamwork.addressed("领头对比一下", names, "c", "领头") == "c"
    assert teamwork.addressed("大家说说", names, "c", "领头") == ""
    two = {"c": "Claude", "s": "Strata Qwen4-3.5b"}
    assert teamwork.addressed("@Strata 审一下", two, "c", "领头") == "s"
    assert teamwork.addressed("strata你审一下", two, "c", "领头") == "s"
    assert teamwork.addressed("@Strata Qwen4-3.5b 审一下", two, "c", "领头") == "s"
    assert teamwork.addressed("stratagem 是什么", two, "c", "领头") == ""
    assert teamwork.addressed("@Strata 审", {"a": "Strata A", "b": "Strata B"}, "a", "领头") == ""   # 分不清就不猜
    assert teamwork.has_word("可以", "可以|确认", short=12)
    assert not teamwork.has_word("可以先这样但是第二条要改一下再给我看看", "可以|确认", short=12)


def test_summary_then_ok_saves_and_starts_fresh(tmp_path):
    from cuddlepuff import i18n
    i18n.set_language("zh")
    _fake.dir = str(tmp_path)
    wd = tmp_path / "wd"; wd.mkdir()
    bus.reset()
    got = []
    conf0 = _fake({"a": "小结：定了 X", "b": "BETA"})
    def conf(aid=""):
        c = conf0(aid); c["brain"]["workdir"] = str(wd); return c
    brain.start(conf, lambda e, p: got.append((e, p)))
    bus.publish("brain.ask", text="这个模块收尾，写小结", image="", targets=["a", "b"], turn_id="s1", speak=True, mode="work", lead="a")
    time.sleep(4)
    assert "小结" in _asked(tmp_path, "a").split("=====")[-2] and _asked(tmp_path, "b") == ""
    bus.publish("brain.ask", text="可以", image="", targets=["a", "b"], turn_id="s2", speak=True, mode="work", lead="a")
    time.sleep(2)
    done = [p for e, p in got if e == "brain.reply" and p["turn_id"] == "s2"]
    assert done and "summary_" in done[0]["text"]
    assert list((wd / "summaries").glob("summary_*.md")) and list((wd / "summaries").glob("discussion_*.md"))
    bus.publish("brain.ask", text="开始第二个模块", image="", targets=["a", "b"], turn_id="s3", speak=True, mode="work", lead="a")
    time.sleep(4)
    last = _asked(tmp_path, "a").split("=====")[-2]
    assert "上一段小结" in last and "定了 X" in last and "收尾" not in last   # 新会话只带小结


def test_work_only_lead_unless_dispatched(tmp_path):
    from cuddlepuff import i18n
    i18n.set_language("zh")
    replies = _run(tmp_path, {"a": "我自己做完了", "b": "BETA"}, targets=["a", "b"], mode="work", lead="a")
    assert [p["agent_id"] for p in replies] == ["a"]                          # 没点名的不开口
    assert "@名字" in _asked(tmp_path, "a") and _asked(tmp_path, "b") == ""


def test_work_dispatch_then_lead_summarises(tmp_path):
    from cuddlepuff import i18n
    i18n.set_language("zh")
    # 领头第一次派活，第二次（汇总）不再派活：用收到的问题里有没有「交回了结果」来区分
    py_lead = "交回了结果"
    words = {"a": "@B：查一下 E:\\\\x.md", "b": "【进度】查完了 → 无"}
    replies = _run(tmp_path, words, targets=["a", "b"], mode="work", lead="a")
    who = [p["agent_id"] for p in replies]
    assert who[0] == "a" and "b" in who and who.count("a") >= 2               # 领头 → 队友 → 领头汇总
    qb = _asked(tmp_path, "b")
    assert "查一下" in qb and "题目" not in qb                                  # 队友只收任务单，不收聊天
    assert "这一轮里已经写出的内容" in qb                                       # 但看得到这一轮领头写的（审核要用）
    assert py_lead in _asked(tmp_path, "a")
    assert who.count("a") <= 1 + teamwork.MAX_DISPATCH                         # 有上限，不会无限来回


def test_empty_review_rules():
    rv, ps = "审核|review", "通过|pass"
    table = "| 规则 | 原句 | 结果 |\n|---|---|---|\n| 竖屏 | width 1088 | 通过 |"
    assert teamwork.table_rows(table) == 1 and teamwork.table_rows("| 规则 | 原句 | 结果 |\n|---|---|---|") == 0
    assert teamwork.table_rows("| 竖屏 |  | 通过 |") == 0                          # 没写对应的原句，不算
    assert teamwork.empty_review("审核 x.md", "【进度】审完了 → 无\n通过", rv, ps)
    assert not teamwork.empty_review("审核 x.md", table, rv, ps)
    assert not teamwork.empty_review("审核 x.md", "1. 画幅写成了横屏", rv, ps)       # 列了问题，没说通过
    assert not teamwork.empty_review("改 a.py", "改好了，测试通过", rv, ps)          # 不是审核，不管


def test_bare_pass_sent_back_once_then_lead_is_told(tmp_path):
    from cuddlepuff import i18n
    i18n.set_language("zh")
    replies = _run(tmp_path, {"a": "@B：审核 E:\\\\x.md", "b": "通过"}, targets=["a", "b"], mode="work", lead="a")
    qb = _asked(tmp_path, "b").split("=====")
    assert "逐条表" in qb[0] and "这次审核不算" in qb[1] and "x.md" in qb[1]                            # 先说清要交表；光说通过就退回
    assert "不算审过" in _asked(tmp_path, "a")                                    # 还不交：领头知道，要告诉用户没审
    who = [p["agent_id"] for p in replies]
    assert who[:4] == ["a", "b", "b", "a"]                                     # 每次派活最多退回一次


def test_review_with_table_is_accepted(tmp_path):
    from cuddlepuff import i18n
    i18n.set_language("zh")
    replies = _run(tmp_path, {"a": "@B：审核 E:\\\\x.md", "b": "| 竖屏 | width 1088 | 通过 |"}, targets=["a", "b"], mode="work", lead="a")
    assert [p["agent_id"] for p in replies][:3] == ["a", "b", "a"]
    assert "这次审核不算" not in _asked(tmp_path, "b")
