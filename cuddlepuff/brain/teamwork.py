"""群聊怎么说话（2026-12-15 用户定）：纯函数，不碰 Qt、不碰总线，只给 brain 用。

总规矩：不重复。大家已经一致的不再提，讨论、审核、修改都只说不同的地方；上下文不越背越长。
- 讨论（discuss）：用户的话同时发给每家（同时发，这一轮天然互相看不见，不补课）；回答只写编号要点；
  从第二轮起，每家只附上一轮别家的回答（编号要点，短），不从头附。
- 执行（work）：用户的话只发给领头；领头用「@名字：任务单」派活，没点到的不开口；
  干活的收任务单、交接卡路径，加上这一轮里已写出的东西（审核要看得到被审的内容）；
  审核必须交逐条表（规则｜原文对应的那句｜通过或不通过），光一句“通过”当没审，退回重做一次；作者只改不通过的几条，复审只核那几条，最多来回 MAX_DISPATCH 轮，谈不拢交给用户定。
- 开头点名：用户的话开头是某家名字（或「领头」），就只发给那一家。
- 收尾：用户说「收尾 / 写小结」，领头写小结；用户回「可以」，存小结和原始讨论，各家开新会话，只带小结。
模式由用户说的话切换（对话窗口管），这里只认 brain.ask 给的 mode。
"""
import re
import time
from pathlib import Path

MODES = ("work", "discuss")
MAX_DISPATCH = 3           # 执行模式里，领头一问最多连着派几轮活（审核来回也算），防止来回烧 token


def card_name(label):
    """卡片名：label 是「卡片名 · 接法 · 模型」，取第一段。"""
    return (label or "").split(" · ")[0].strip()


def pick_lead(targets, lead):
    """领头：用户选的那家（必须在这次勾选里），否则勾选里的第一家。"""
    return lead if lead in targets else (targets[0] if targets else "")


def last_answers(log):
    """log 最后一条是用户这句；取它前一句用户的话之后各家的回答（就是上一轮）。"""
    users = [i for i, e in enumerate(log) if e["who"] == "user"]
    if not users:
        return []
    end = users[-1]
    start = users[-2] if len(users) > 1 else -1
    return [e for e in log[start + 1:end] if e["who"] != "user"]


def this_turn(log):
    """执行模式派活用：用户最后那句话之后，这一轮里各家已经写的（领头的方案、队友交回的），原文全给。
    审核的人要看得到要审的东西（2026-12-15 用户指出）。"""
    users = [i for i, e in enumerate(log) if e["who"] == "user"]
    start = users[-1] if users else -1
    return [e for e in log[start + 1:] if e["who"] != "user"]


def has_word(text, words, short=0):
    """words 是「a|b|c」（语言文件里给）；short>0 时，整句超过这么多字就不算（“可以”这种确认只认短句）。"""
    s = (text or "").strip()
    if short and len(s) > short:
        return False
    low = s.lower()
    return any(w and w.lower() in low for w in (words or "").split("|"))


def only_stop(text, words):
    """整句话就是叫停（“停”“停下”“stop”），前后标点、空格不算。“别停”“为什么停了”这种不算。"""
    s = re.sub(r"[\W_]+", " ", (text or "").lower()).strip()
    return bool(s) and s in [w.strip().lower() for w in (words or "").split("|")]


def addressed(text, names, lead, lead_word):
    """用户开头点名了谁：开头是「@名字」「名字」或「领头」就只发给那一家；没点名返回空。"""
    s = (text or "").strip().lstrip("@").lower()
    if lead_word and s.startswith(lead_word.lower()):
        return lead
    for aid, nm in sorted(names.items(), key=lambda kv: -len(kv[1])):
        if nm and s.startswith(nm.lower()):
            return aid
    # 只叫名字的第一个词也认（卡片叫「Strata Qwen4-3.5b」，写 @Strata 就行）；两家第一个词一样就不猜
    firsts = [(aid, nm.split()[0].lower()) for aid, nm in names.items() if nm.split()]
    hits = [aid for aid, w in firsts if s.startswith(w) and not re.match(r"[a-z0-9_]", s[len(w):])]
    return hits[0] if len(hits) == 1 else ""


def parse_dispatch(text, names):
    """领头回复里的派活：行首「@名字」开头的一段算一张任务单，到下一个 @ 行或结尾为止。
    names: {agent_id: 卡片名}。返回 [(agent_id, 任务单)]；不认识的名字不算。"""
    by_len = sorted(names.items(), key=lambda kv: -len(kv[1]))
    out, cur = [], None
    for line in (text or "").splitlines():
        s = line.strip()
        hit = None
        if s.startswith("@"):
            body = s[1:]
            for aid, nm in by_len:
                if nm and body.lower().startswith(nm.lower()):
                    hit = (aid, body[len(nm):].lstrip(" :：,，-—"))   # i18n-ok 全角标点，不是界面文字
                    break
        if hit:
            cur = [hit[0], [hit[1]] if hit[1] else []]
            out.append(cur)
        elif cur is not None:
            cur[1].append(line)
    tasks = []
    for aid, lines in out:
        task = "\n".join(lines).strip()
        if task:
            tasks.append((aid, task))
    return tasks


def table_rows(text):
    """回答里审核表的有效行数：用竖线分栏、至少三栏、每栏都写了东西；表头和分隔线不算。"""
    rows = 0
    for line in (text or "").splitlines():
        s = line.strip()
        if not s.startswith("|"):
            continue
        cells = [c.strip() for c in s.strip("|").split("|")]
        if cells and all(c and not c.strip("-: ") for c in cells):
            rows = 0                       # 分隔线：它上面那行是表头，从这里重新数
        elif len(cells) >= 3 and all(cells):
            rows += 1
    return rows


def empty_review(task, answer, review_words, pass_words):
    """审核没真干活：说了“通过”，却没有逐条表（2026-12-15 用户定：光一句“通过”当没审）。
    只看任务单里提到审核的，免得误伤正常交活时写的“测试通过”。列了问题、没说通过的也不管。"""
    return has_word(task, review_words) and has_word(answer, pass_words) and not table_rows(answer)


def save_summary(workdir, summary, entries, name_of, stamp_of=None):
    """收尾：小结和这一段的原始讨论存到 <工作文件夹>/summaries/，返回 (小结路径, 原始记录路径)；没工作文件夹返回空。"""
    if not workdir:
        return "", ""
    d = Path(workdir) / "summaries"
    try:
        d.mkdir(parents=True, exist_ok=True)
        ts = time.strftime("%Y%m%d_%H%M%S")
        s = d / f"summary_{ts}.md"
        r = d / f"discussion_{ts}.md"
        s.write_text(summary or "", encoding="utf-8")
        r.write_text("\n\n".join(f"[{(stamp_of(e) if stamp_of else '')}{name_of(e)}]\n{e['text']}" for e in entries),
                     encoding="utf-8")
        return str(s), str(r)
    except OSError:
        return "", ""
