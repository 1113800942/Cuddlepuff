"""chat 模块的「简介」小窗口（2026-12-12 用户定：替掉对话窗口顶上的「置顶」按钮）。
只放作者的作品和平台链接，点了用系统浏览器打开；带邀请码 / 推荐码的链接都写在下面 LINKS 里，只改这一处。
不认识别的模块；声音克隆的链接和 speech.clone.ONLINE_CLONE_URL 必须一样（tests/test_chat_about.py 查）。"""
from cuddlepuff import theme, __version__
from cuddlepuff import i18n
from cuddlepuff.i18n import t

INVITE = "inviteCode=aolwbd1n"   # RunningHub 邀请码

# (分组的文字键, [(显示名或文字键, 网址), ...])；显示名以 "about." 开头的按语言翻译，其余是产品名、平台名，不翻
LINKS = [
    ("about.director", [
        ("GitHub", "https://github.com/1113800942/comfy-h3md-director"),
        ("Civitai", "https://civitai.com/models/3037225"),
        ("RunningHub", f"https://www.runninghub.ai/zh-cn/post/2127543490477690882?{INVITE}"),
    ]),
    ("about.sheet", [
        ("GitHub", "https://github.com/1113800942/ComfyUI-H3MD-Character-Sheet-Designer"),
        ("Civitai", "https://civitai.com/models/3076073"),
    ]),
    ("about.youtube", [
        ("YouTube", "https://www.youtube.com/channel/UC1H4UDuSqD6M7BqLUlVy9lA"),
    ]),
    ("about.rh_apps", [
        ("about.voice_clone", f"https://www.runninghub.ai/zh-cn/ai-detail/2131983319041675266?{INVITE}"),
        ("about.skin_maker", f"https://www.runninghub.ai/zh-cn/ai-detail/2132006355690442753?{INVITE}"),
    ]),
    ("about.cloud", [
        ("about.runpod", "https://console.runpod.io/deploy?template=z2l9rlh12s&ref=l0on1mra"),
        ("about.runcomfy", "https://www.runcomfy.com/?ref=h3md"),
    ]),
]

# ComfyUI Wiki 新闻报道过 H3MD 导演台（2026-11-23）；用户定：小字放在下面，想看的自己点。有这些语言的版本，其他语言用英文版
NEWS_PATH = "news/2026-11-23-h3md-director"
NEWS_LANGS = ("zh", "en", "es", "fr", "ja", "ko", "ru")
NEWS_BLUE = {"cream": "#1565C0", "sea": "#1565C0", "night": "#8AB4F8"}   # 用户要蓝色；夜间用浅蓝，深底上看得清


def news_url(lang=None):
    lang = (lang or i18n.current() or "en").split("-")[0].lower()
    return f"https://comfyui-wiki.com/{lang if lang in NEWS_LANGS else 'en'}/{NEWS_PATH}"


def all_urls():
    return [u for _, items in LINKS for _, u in items]


def build_dialog(parent):   # i18n-fresh：每次打开都新建；截图检查也用它
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QDialog, QHBoxLayout, QLabel, QPushButton, QVBoxLayout
    dlg = QDialog(parent); dlg.setWindowTitle(f"{t('about.title')}  v{__version__}"); dlg.setObjectName("plain")   # 版本号只显示在窗口标题这一处（用户定）
    dlg.setStyleSheet(theme.window_qss()); dlg.resize(460, 420)
    v = QVBoxLayout(dlg); v.setSpacing(10)
    intro = QLabel(t("about.intro")); intro.setWordWrap(True); v.addWidget(intro)
    # 新闻：一行蓝色小字的链接，紧跟在长视频介绍下面（用户定，放最底下会被忽略）
    blue = NEWS_BLUE.get(theme.current(), NEWS_BLUE["cream"])
    news = QLabel(f'<a href="{news_url()}" style="color:{blue};text-decoration:underline">{t("about.news")}</a>')
    news.setObjectName("muted"); news.setOpenExternalLinks(True); news.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
    news.setWordWrap(True); v.addWidget(news)
    works = QLabel(t("about.works")); works.setWordWrap(True); v.addWidget(works)
    acc = theme.colors()["accent"]   # 链接用主题强调色、加粗加下划线，三个主题都看得清（同导入声音窗口）
    for head, items in LINKS:
        h = QLabel(t(head)); h.setObjectName("h2"); h.setWordWrap(True); v.addWidget(h)
        links = "　·　".join(
            f'<a href="{url}" style="color:{acc};font-weight:700;text-decoration:underline">'
            f'{t(name) if name.startswith("about.") else name}</a>' for name, url in items)
        lab = QLabel(links); lab.setOpenExternalLinks(True); lab.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
        lab.setWordWrap(True); v.addWidget(lab)
    note = QLabel(t("about.referral_note")); note.setObjectName("muted"); note.setWordWrap(True); v.addWidget(note)
    v.addStretch()
    row = QHBoxLayout(); row.addStretch()
    close = QPushButton(t("about.close")); close.setObjectName("soft"); close.clicked.connect(dlg.accept)
    row.addWidget(close); v.addLayout(row)
    return dlg


def open_dialog(parent):
    build_dialog(parent).exec()
