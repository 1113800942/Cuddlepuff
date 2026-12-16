"""legal 模块：使用协议与免责声明（2026-12-15 用户定）。
- 第一次打开桌宠时弹出，勾“我已阅读并同意”、点“同意并继续”才能用；不同意就退出。
- 设置窗口左下角的“免责声明”点进去也是这一份（只看，不用再同意）。
一份总的协议，一屏以内；各家的使用条款只列链接供参考，不用逐家点进去同意。
协议改了内容就把 VERSION 加一，用户下次打开会再问一次。
不认识别的模块；记不记得“已同意”由组装处（__main__）存进设置。"""
from cuddlepuff import theme
from cuddlepuff.i18n import t

VERSION = 1

# 各家使用条款（2026-12-15 逐个打开核对过；x.ai 的页面挡脚本访问，浏览器能打开）
VENDOR_LINKS = [
    ("Anthropic · Claude", "https://www.anthropic.com/legal/consumer-terms"),
    ("Anthropic · Usage Policy", "https://www.anthropic.com/legal/aup"),
    ("Claude Code", "https://code.claude.com/docs/en/legal-and-compliance"),
    ("OpenAI · Codex / ChatGPT", "https://openai.com/policies/terms-of-use/"),
    ("OpenAI · Usage Policies", "https://openai.com/policies/usage-policies/"),
    ("Google · Gemini API", "https://ai.google.dev/gemini-api/terms"),
    ("Google · Antigravity / Gemini CLI", "https://antigravity.google/terms"),
    ("xAI · Grok", "https://x.ai/legal/terms-of-service"),
    ("DeepSeek", "https://cdn.deepseek.com/policies/en-US/deepseek-terms-of-use.html"),
    ("Mistral", "https://mistral.ai/terms"),
]


def build_dialog(parent=None, require=False):   # i18n-fresh：每次打开都新建
    """require=True：第一次打开时用，要勾选同意才能点“同意并继续”；False：只是查看。"""
    from PySide6.QtCore import Qt
    from PySide6.QtWidgets import QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton, QScrollArea, QVBoxLayout, QWidget
    dlg = QDialog(parent, Qt.Dialog | Qt.WindowStaysOnTopHint) if require else QDialog(parent)
    dlg.setWindowTitle(t("legal.title")); dlg.setObjectName("plain")
    dlg.setStyleSheet(theme.window_qss()); dlg.resize(560, 640)
    v = QVBoxLayout(dlg); v.setSpacing(10)
    head = QLabel(t("legal.title")); head.setObjectName("h2"); v.addWidget(head)
    area = QScrollArea(); area.setWidgetResizable(True); area.setFrameShape(QScrollArea.NoFrame)
    box = QWidget(); bv = QVBoxLayout(box); bv.setContentsMargins(0, 0, 8, 0); bv.setSpacing(10)
    body = QLabel(t("legal.body")); body.setWordWrap(True); body.setTextInteractionFlags(Qt.TextSelectableByMouse)
    bv.addWidget(body)
    sub = QLabel(t("legal.vendors")); sub.setObjectName("h2"); sub.setWordWrap(True); bv.addWidget(sub)
    acc = theme.colors()["accent"]   # 链接用主题强调色、加粗加下划线，三个主题都看得清（同“简介”窗口）
    links = "<br>".join(f'<a href="{u}" style="color:{acc};font-weight:700;text-decoration:underline">{n}</a>'
                        for n, u in VENDOR_LINKS)
    lab = QLabel(links); lab.setOpenExternalLinks(True); lab.setTextInteractionFlags(Qt.LinksAccessibleByMouse)
    lab.setWordWrap(True); bv.addWidget(lab)
    bv.addStretch(); area.setWidget(box); v.addWidget(area, 1)
    row = QHBoxLayout()
    if require:
        chk = QCheckBox(t("legal.agree_check")); v.addWidget(chk)
        no = QPushButton(t("legal.decline")); no.setObjectName("soft"); no.clicked.connect(dlg.reject)
        ok = QPushButton(t("legal.accept")); ok.setObjectName("primary"); ok.setEnabled(False)
        chk.toggled.connect(ok.setEnabled); ok.clicked.connect(dlg.accept)
        row.addStretch(); row.addWidget(no); row.addWidget(ok)
    else:
        close = QPushButton(t("legal.close")); close.setObjectName("soft"); close.clicked.connect(dlg.accept)
        row.addStretch(); row.addWidget(close)
    v.addLayout(row)
    return dlg


def ask_first_time(parent=None):
    """第一次打开：返回 True＝同意了。"""
    from PySide6.QtWidgets import QDialog
    return build_dialog(parent, require=True).exec() == QDialog.Accepted


def open_dialog(parent=None):
    build_dialog(parent, require=False).exec()
