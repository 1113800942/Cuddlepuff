"""群规（2026-12-15）：谁一进来就交给谁；基础技能不用勾也给；改了重新给；没有群规时和以前一样。"""
import threading, time
from cuddlepuff import brain, bus, i18n
from cuddlepuff.brain import group_rules
from test_queue import _start, _ask, _wait, _team


def test_load(tmp_path):
    assert group_rules.load(str(tmp_path)) == ("", [], "") and group_rules.load("") == ("", [], "")
    f = tmp_path / "GROUP_RULES.md"
    f.write_text("---\nbase_skills: a, b-c\n---\n# R\nask first", encoding="utf-8")
    txt, base, mark = group_rules.load(str(tmp_path))
    assert txt == "# R\nask first" and base == ["a", "b-c"] and mark
    f.write_text("no header", encoding="utf-8")
    assert group_rules.load(str(tmp_path))[:2] == ("no header", []) and group_rules.load(str(tmp_path))[2] != mark


def test_given_once_base_skill_without_tick_and_again_after_change(tmp_path):
    asked, replies = _start(tmp_path, "print('ok')", skills_on=[])
    f = tmp_path / "GROUP_RULES.md"; f.write_text("---\nbase_skills: dance\n---\nRULE-ONE", encoding="utf-8")
    path = str(tmp_path / "skills" / "dance" / "SKILL.md")
    for i, q in enumerate(("Q1", "Q2")):
        _ask(q, q); assert _wait(lambda: len(replies()) == i + 1)
    a = [x[0] for x in asked()]
    assert "RULE-ONE" in a[0] and "- dance: " + path in a[0]
    assert "RULE-ONE" not in a[1] and path not in a[1]                    # 同一段会话不重复给
    f.write_text("---\nbase_skills: dance\n---\nRULE-TWO", encoding="utf-8")
    _ask("Q3", "Q3"); assert _wait(lambda: len(replies()) == 3)
    assert "RULE-TWO" in asked()[2][0]


def test_reviewer_gets_rules_too(tmp_path):
    i18n.set_language("zh")
    (tmp_path / "GROUP_RULES.md").write_text("RULE-ALL", encoding="utf-8")
    asked, replies, ask = _team(tmp_path, "print('done' if me == 'b' else ('end' if 'done' in q else '@Beta Big-4b: look'))")
    ask("GO", "t1")
    assert _wait(lambda: any(a[-1] == "b" for a in asked()))
    assert all("RULE-ALL" in [a for a in asked() if a[-1] == who][0][0] for who in "ab")
