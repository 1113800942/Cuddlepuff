"""群规（2026-12-15 用户定）：用户自己写的规矩，放在 AI 工作文件夹里的 GROUP_RULES.md；谁一进来就交给谁，改了会重新交。
没有这个文件就什么都不做。开头可以写一段 ---，里面 base_skills: 名字, 名字 ——这些技能不用勾，每个 AI 一进来就先读。
纯函数：不用 Qt、不碰总线，只给 brain 用。"""
import hashlib, re
from pathlib import Path

FILE_NAME = "GROUP_RULES.md"
LIMIT = 8000            # 太长的截断：每个 AI 进来都要读一遍，规矩要短


def load(workdir):
    """返回 (正文, 基础技能名列表, 记号)。记号随内容变，用来判断这个 AI 拿到的是不是最新的。没有群规返回 ("", [], "")。"""
    if not workdir:
        return "", [], ""
    try:
        txt = (Path(workdir) / FILE_NAME).read_text(encoding="utf-8-sig", errors="replace")
    except OSError:
        return "", [], ""
    base, body = [], txt
    m = re.match(r"\s*---[ \t]*\r?\n(.*?)\r?\n---[ \t]*(?:\r?\n|$)", txt, re.S)
    if m:
        body = txt[m.end():]
        for line in m.group(1).splitlines():
            k, _, v = line.partition(":")
            if k.strip() == "base_skills":
                base = [x.strip() for x in v.split(",") if x.strip()]
    body = body.strip()[:LIMIT]
    return body, base, "\0rules:" + hashlib.md5(txt.encode("utf-8")).hexdigest() if body or base else ""
