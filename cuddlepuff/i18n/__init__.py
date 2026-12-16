"""i18n 公共部分：所有界面文字都从语言文件取，代码里不直接写界面文字。
英文 en.json 是底，必须齐全；其他语言（如 zh.json）缺的键自动退回英文。
语言默认跟系统语言走（"auto"），设置里也能手动选；新语言只要在 locales 里加一个 <代码>.json。"""
import json
from pathlib import Path

_DIR = Path(__file__).with_name("locales")
BASE = "en"
_cache = {}
_lang = None

# 各语言用它自己的写法显示（语言名不翻译），供语言下拉框和语音识别语言下拉框用
LANG_NAMES = {
    "en": "English", "zh": "中文", "ja": "日本語", "ko": "한국어", "es": "Español",
    "fr": "Français", "de": "Deutsch", "ru": "Русский", "pt": "Português",
}


def available():
    """已有语言文件的语言代码，英文排第一。"""
    codes = sorted(p.stem for p in _DIR.glob("*.json"))
    return [BASE] + [c for c in codes if c != BASE]


def _table(code):
    if code not in _cache:
        try:
            _cache[code] = json.loads((_DIR / f"{code}.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            _cache[code] = {}
    return _cache[code]


def system_language():
    """系统界面语言的两字母代码（zh_CN → zh）；没有对应语言文件就用英文。"""
    name = ""
    try:
        from PySide6.QtCore import QLocale
        name = QLocale.system().name()
    except Exception:
        import locale
        name = (locale.getlocale()[0] or "")
    code = name.replace("-", "_").split("_")[0].lower()
    return code if code in available() else BASE


def set_language(code):
    """code："auto" 跟系统；或某个语言代码。没有这个语言文件就用英文。"""
    global _lang
    _lang = system_language() if code in ("", None, "auto") else (code if code in available() else BASE)
    return _lang


def current():
    return _lang or set_language("auto")


def all_values(key):
    """这个键在每种语言里的写法（去重）：认 AI 回复里的固定标记用（不管 AI 用哪种语言写）。"""
    out = []
    for code in available():
        s = _table(code).get(key)
        if s and s not in out:
            out.append(s)
    return out


def t(key, **kw):
    """取当前语言的文字；当前语言没有就用英文；英文也没有就返回键名（质检会查出来）。"""
    s = _table(current()).get(key)
    if s is None:
        s = _table(BASE).get(key, key)
    return s.format(**kw) if kw else s
