"""技能库（2026-12-15 用户定）：装（文件夹 / 压缩包）、同名更新先备份、删除可恢复；交给 AI：目录总给，
勾上的技能能读硬盘的只给位置、只能聊文字的贴全文；中途新勾的下一句补给在场的 AI。"""
import os, threading, zipfile
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from cuddlepuff import brain, bus, contracts, i18n
from cuddlepuff.brain import skills
from cuddlepuff.i18n import t


def _make_skill(root, name, desc, body="rules here"):
    d = root / name; d.mkdir(parents=True)
    (d / "SKILL.md").write_text(f"---\nname: {name}\ndescription: {desc}\n---\n\n# {name}\n{body}\n", encoding="utf-8")
    (d / "references").mkdir(); (d / "references" / "a.md").write_text("ref", encoding="utf-8")
    return d


def test_install_update_delete(tmp_path):
    wd = tmp_path / "wd"; src = tmp_path / "src"
    _make_skill(src, "h3md-prompt", "H3MD Director prompts")
    assert skills.install(src / "h3md-prompt", wd) == "h3md-prompt"
    # 压缩包：插件那种套了几层文件夹的也认
    z = tmp_path / "multiswap.zip"
    inner = _make_skill(tmp_path / "plug" / "skills", "h3md-multiswap", "multi-person swap")
    with zipfile.ZipFile(z, "w") as zf:
        for p in inner.rglob("*"):
            zf.write(p, "h3md-multiswap/skills/h3md-multiswap/" + str(p.relative_to(inner)).replace("\\", "/"))
    assert skills.install(z, wd) == "h3md-multiswap"
    names = [s["name"] for s in skills.list_skills(wd)]
    assert names == ["h3md-multiswap", "h3md-prompt"]
    assert (wd / "skills" / "h3md-multiswap" / "references" / "a.md").is_file()       # 整个文件夹都装进来
    # 同名再装＝更新：先问得出“已有”，旧版进 _backup
    info = skills.inspect(src / "h3md-prompt", wd)
    assert info["exists"] and info["old_updated"] > 0
    assert skills.install(src / "h3md-prompt", wd) == "h3md-prompt"
    assert any(p.name.startswith("h3md-prompt_old_") for p in (wd / "skills" / "_backup").iterdir())
    # 删除＝移进 _backup
    assert skills.delete("h3md-prompt", wd)
    assert [s["name"] for s in skills.list_skills(wd)] == ["h3md-multiswap"]
    assert any(p.name.startswith("h3md-prompt_deleted_") for p in (wd / "skills" / "_backup").iterdir())
    # 不是技能的不装
    (tmp_path / "junk").mkdir()
    assert skills.inspect(tmp_path / "junk", wd) is None and skills.install(tmp_path / "junk", wd) == ""


def test_prompt_text_disk_vs_api(tmp_path):
    i18n.set_language("zh")
    wd = tmp_path / "wd"
    _make_skill(wd / "skills", "dance", "dance rules", body="DANCE-BODY")
    _make_skill(wd / "skills", "fight", "fight rules", body="FIGHT-BODY")
    disk, sent = skills.prompt_text(wd, ["dance"], True, t=t)
    assert "dance rules" in disk and "fight rules" in disk and "SKILL.md" in disk      # 目录总给
    assert "DANCE-BODY" not in disk and sent == ["dance"]                              # 能读硬盘：不贴全文
    api, _ = skills.prompt_text(wd, ["dance"], False, t=t)
    assert "DANCE-BODY" in api and "FIGHT-BODY" not in api                             # 只能聊文字：贴勾上的全文
    later, sent2 = skills.prompt_text(wd, ["dance", "fight"], False, already={"dance"}, first=False, t=t)
    assert "FIGHT-BODY" in later and "DANCE-BODY" not in later
    assert str(wd / "skills") not in later                                             # 不是第一次：不再给整个目录
    assert sent2 == ["fight"]
    assert skills.prompt_text(tmp_path / "empty", ["x"], True, t=t) == ("", [])


def test_brain_gives_skills_and_new_ticks(monkeypatch, tmp_path):
    i18n.set_language("zh")
    bus.reset(); brain._seats.clear(); brain._log.clear()
    _make_skill(tmp_path / "skills", "dance", "dance rules", body="DANCE-BODY")
    _make_skill(tmp_path / "skills", "fight", "fight rules", body="FIGHT-BODY")
    on = {"v": ["dance"]}; seen = []
    def fake_ask(b, st, text, image, post):
        seen.append(text); return "好", True, ""
    monkeypatch.setattr(brain, "ask_one", fake_ask)
    conf = lambda aid: {"brain": {"label": "Gemini", "workdir": str(tmp_path), "mode": "openai", "skills_on": on["v"]}}
    done = threading.Event()
    brain.start(conf, lambda e, p: (contracts.check(e, p), done.set() if e == "brain.reply" else None))
    bus.publish("brain.ask", text="跳个舞", image="", targets=["g"], turn_id="t1", speak=False, mode="work", lead="")
    assert done.wait(5); done.clear()
    assert "DANCE-BODY" in seen[0] and "fight rules" in seen[0]
    on["v"] = ["dance", "fight"]                                                       # 中途新勾
    bus.publish("brain.ask", text="再打一场", image="", targets=["g"], turn_id="t2", speak=False, mode="work", lead="")
    assert done.wait(5)
    assert "FIGHT-BODY" in seen[1] and "DANCE-BODY" not in seen[1]                     # 只补新勾的


def test_skill_windows_build():
    from PySide6.QtWidgets import QApplication
    app = QApplication.instance() or QApplication([])
    from cuddlepuff.chat import skills_ui
    state = {"on": ["a"]}
    lib = {"list": lambda: [{"name": "a", "title": "a", "description": "A", "folder": ".", "updated": 0}],
           "get_on": lambda: state["on"], "set_on": lambda n: state.update(on=list(n)),
           "inspect": lambda p: None, "install": lambda p: "", "delete": lambda n: True}
    from PySide6.QtWidgets import QCheckBox
    d = skills_ui.build_pick(None, lib)
    c = d.findChildren(QCheckBox)[0]; assert c.isChecked()
    c.setChecked(False); assert state["on"] == []
    m = skills_ui.build_manage(None, lib)
    assert m.windowTitle() == t("skills.manage_title")
