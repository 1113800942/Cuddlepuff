"""交接卡（2026-12-15 用户定）：AI 中途额度用完、换别的 AI 接手时，新来的一进来就知道做到哪了。
三样东西，都由软件自己收，不另外花 token：
- 时间：软件给每条记录打的时间（不靠 AI 自己报）；
- 进度：群规要求每个 AI 回答最后带一行【进度】做完了什么 → 下一步干什么，软件把最新的摘出来；
- 动作：ACP 接法报上来的“读 / 写了哪个文件、跑了什么命令”。
不用 Qt，不认识界面；brain 把对话记录交进来，拿回交接卡文字。"""
import re, time
from pathlib import Path
from cuddlepuff.i18n import all_values, t

KEEP_PROGRESS = 4       # 交接卡里留最近几条进度
KEEP_ACTIONS = 15       # 留最近几个动作
FILE_NAME = "handoff.md"


def stamp(ts):
    return time.strftime("%m-%d %H:%M", time.localtime(ts)) if ts else ""


def _label_re():
    labels = [re.escape(s.strip()) for s in all_values("brain.progress_label") if s.strip()]
    return re.compile(r"^\s*(?:\*\*)?(?:%s)(?:\*\*)?\s*[:\uff1a]?\s*(.+?)\s*$" % "|".join(labels or [r"\[Progress\]"]), re.M)


def progress_of(text):
    """AI 回复里最后一行【进度】…；没有返回空。"""
    hits = _label_re().findall(text or "")
    return hits[-1].strip().strip("*").strip() if hits else ""


def build(entries, user_name):
    """entries：对话记录 [{who, agent_id, text, time, tools}]。没有任何进度和动作时返回空（刚开始的对话不用交接）。"""
    progress, actions = [], []
    for e in entries:
        if e.get("who") == "user" or e.get("who") == user_name:
            continue
        p = progress_of(e.get("text", ""))
        if p:
            progress.append(f"- {stamp(e.get('time'))} {e['who']}: {p}")
        for a in e.get("tools") or []:
            line = f"- {stamp(e.get('time'))} {e['who']}: {a}"
            if not actions or actions[-1] != line:
                actions.append(line)
    if not progress and not actions:
        return ""
    goal = next((e.get("text", "") for e in reversed(entries) if e.get("who") == "user" and e.get("text")), "")   # 用户最近一次的要求
    parts = [t("brain.handoff_head")]
    if goal:
        parts.append(t("brain.handoff_goal", text=goal[:300] + ("…" if len(goal) > 300 else "")))
    if progress:
        parts.append(t("brain.handoff_progress") + "\n" + "\n".join(progress[-KEEP_PROGRESS:]))
    if actions:
        parts.append(t("brain.handoff_actions") + "\n" + "\n".join(actions[-KEEP_ACTIONS:]))
    return "\n\n".join(parts)


def write(workdir, card):
    """存一份到 AI 的工作文件夹（用户和接手的 AI 都能打开看）。失败不影响聊天。"""
    if not workdir or not card:
        return ""
    try:
        f = Path(workdir) / FILE_NAME
        f.write_text(card + "\n", encoding="utf-8")
        return str(f)
    except OSError as e:
        print(f"[handoff] write failed: {e}", flush=True)
        return ""
