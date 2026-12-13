from cuddlepuff import i18n


def test_english_is_base_and_complete():
    assert i18n.available()[0] == "en"
    en = i18n._table("en")
    for code in i18n.available():
        missing = [k for k in i18n._table(code) if k not in en]
        assert not missing, f"{code} has keys the English base lacks: {missing}"


def test_switch_and_fallback():
    i18n.set_language("zh")
    assert i18n.t("menu.quit") == "退出"
    assert i18n.t("comfy.done_summary", m=1, s=5) == "ComfyUI 跑完了，用时 1 分 5 秒"
    i18n.set_language("en")
    assert i18n.t("menu.quit") == "Quit"
    i18n.set_language("xx")              # no such language file → English
    assert i18n.current() == "en"
    assert i18n.t("no.such.key") == "no.such.key"


def test_auto_follows_system():
    assert i18n.set_language("auto") in i18n.available()


def test_character_names_are_real_names_not_single_letters():
    """角色菜单不能只显示一个字母（2026-12-13 英文版里 C、B、G、D 只剩单个字母）。"""
    import json
    from pathlib import Path
    for f in sorted((Path(__file__).resolve().parents[1] / "cuddlepuff" / "i18n" / "locales").glob("*.json")):
        d = json.loads(f.read_text(encoding="utf-8"))
        for k, v in d.items():
            if k.startswith("char."):
                assert len(v.strip()) > 1, (f.name, k, v)
