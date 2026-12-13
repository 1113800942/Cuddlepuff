"""「简介」窗口（2026-12-12 替掉「置顶」）：链接表、和别处同一链接是否一致、九种语言都有文字。"""
import json
from pathlib import Path
from cuddlepuff.chat import about, ONLINE_SKIN_URL

LOCALES = Path(__file__).resolve().parents[1] / "cuddlepuff" / "i18n" / "locales"


def test_links_are_https_and_unique():
    urls = about.all_urls()
    assert urls and len(urls) == len(set(urls))
    assert all(u.startswith("https://") for u in urls)


def test_runninghub_links_carry_invite_code():
    for u in about.all_urls():
        if "runninghub.ai" in u:
            assert "inviteCode=aolwbd1n" in u, u


def test_same_links_as_elsewhere():
    from cuddlepuff.speech.clone import ONLINE_CLONE_URL
    urls = about.all_urls()
    assert ONLINE_CLONE_URL in urls
    assert ONLINE_SKIN_URL in urls


def test_every_locale_has_about_texts_and_no_pin():
    keys = {"chat.about", "about.title", "about.intro", "about.works", "about.news", "about.referral_note", "about.close"}
    keys |= {h for h, _ in about.LINKS}
    keys |= {n for _, items in about.LINKS for n, _ in items if n.startswith("about.")}
    files = sorted(LOCALES.glob("*.json"))
    assert len(files) == 9
    for f in files:
        d = json.loads(f.read_text(encoding="utf-8"))
        assert keys <= set(d), (f.name, keys - set(d))
        assert "chat.pin" not in d and "chat.unpin" not in d


def test_news_link_follows_language():
    assert about.news_url("zh") == "https://comfyui-wiki.com/zh/news/2026-11-23-h3md-director"
    assert about.news_url("ja") == "https://comfyui-wiki.com/ja/news/2026-11-23-h3md-director"
    assert about.news_url("de") == "https://comfyui-wiki.com/en/news/2026-11-23-h3md-director"   # 没有德文版：用英文


def test_english_about_texts_are_all_english():
    import re
    d = json.loads((LOCALES / "en.json").read_text(encoding="utf-8"))
    for k, v in d.items():
        if k.startswith("about.") or k in ("chat.about", "clone.online", "skin.online"):
            assert not re.search(r"[\u3040-\u30ff\u3400-\u9fff\uac00-\ud7af]", v), (k, v)


def test_version_is_one_number_everywhere():
    """版本号只在 cuddlepuff/__init__.py 写一次，pyproject.toml 和 uv.lock 跟它一致，简介窗口标题显示它。"""
    import re
    from cuddlepuff import __version__
    root = Path(__file__).resolve().parents[1]
    assert re.fullmatch(r"\d+\.\d+\.\d+", __version__)
    assert f'version = "{__version__}"' in (root / "pyproject.toml").read_text(encoding="utf-8")
    assert f'name = "cuddlepuff"\nversion = "{__version__}"' in (root / "uv.lock").read_text(encoding="utf-8")
    src = (root / "cuddlepuff" / "chat" / "about.py").read_text(encoding="utf-8")
    assert "v{__version__}" in src and src.count("__version__") == 2   # 只在窗口标题一处显示
