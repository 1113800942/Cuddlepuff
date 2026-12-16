"""启动入口：把各模块拼起来。模块之间不互相 import，只在这里组装。"""
import os, sys, threading
from pathlib import Path
from cuddlepuff import avatar, brain, bus, display, settings, shell, i18n, theme
from cuddlepuff.i18n import t
from cuddlepuff.sources import comfy, snip, voice


def _log_to_file_if_no_console():
    """用 pythonw 启动时没有黑窗口，print 和报错改写进项目里的 _logs\\cuddlepuff.log（超过 1 MB 时旧的改名 .old）。"""
    if sys.stderr is not None and sys.stdout is not None:
        return
    logs = Path(__file__).resolve().parents[1] / "_logs"
    logs.mkdir(exist_ok=True)
    log = logs / "cuddlepuff.log"
    if log.exists() and log.stat().st_size > 1_000_000:
        log.replace(log.with_suffix(".log.old"))
    f = open(log, "a", encoding="utf-8", buffering=1)
    sys.stdout = sys.stderr = f
    import time
    print(f"===== start {time.strftime('%Y-%m-%d %H:%M:%S')} =====")


def _first_text_scale():
    """文字大小：设置里有就用；没有就沿用旧版对话窗口自己记的倍数（chat_ui.json 的 zoom）。"""
    s = settings.load()
    if "text_scale" in s:
        return s["text_scale"]
    try:
        import json
        return float(json.loads((settings.path().parent / "chat_ui.json").read_text(encoding="utf-8")).get("zoom", 1.0))
    except (OSError, ValueError):
        return 1.0


def _skill_lib():
    """技能库（2026-12-15）：对话窗口只认这几样函数；库在 brain.skills，勾选存在设置里。"""
    from cuddlepuff.brain import skills
    wd = lambda: str(settings.workdir())
    def set_on(names):
        s = settings.load(); s["skills_on"] = list(names); settings.save(s)
    return {"list": lambda: skills.list_skills(wd()), "get_on": lambda: list(settings.load().get("skills_on") or []),
            "set_on": set_on, "inspect": lambda p: skills.inspect(p, wd()), "install": lambda p: skills.install(p, wd()),
            "delete": lambda n: skills.delete(n, wd()), "folder": lambda: str(skills.lib_dir(wd()))}


def main():
    _log_to_file_if_no_console()
    i18n.set_language(settings.load().get("ui_language", "auto"))   # 界面语言：跟系统或用户手选
    theme.set_theme(settings.load().get("theme", "cream"))           # 预制风格
    theme.set_scale(_first_text_scale())                             # 全部窗口的文字大小
    from PySide6.QtCore import QObject, Signal
    from PySide6.QtWidgets import QApplication

    class Relay(QObject):
        """后台线程（大脑）发来的消息，经 Qt 信号排队回到界面线程再发到 bus。"""
        sig = Signal(str, dict)

    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)
    theme.load_fonts(app)                # 随程序带的思源黑体
    single = shell.claim_single_instance()   # 只开一个：已经在运行就叫它出来，自己退出
    if single is None:
        return
    from cuddlepuff import legal          # 使用协议（2026-12-15 用户定）：第一次打开先同意，不同意就退出
    if settings.load().get("legal_agreed", 0) != legal.VERSION:
        if not legal.ask_first_time():
            return
        s = settings.load(); s["legal_agreed"] = legal.VERSION; settings.save(s)
    bus.subscribe("ui.open_legal", lambda: legal.open_dialog(QApplication.activeWindow()))   # 设置里“免责声明”
    relay = Relay()
    relay.sig.connect(lambda event, payload: bus.publish(event, **payload))
    win = shell.create_window(avatar.create_view(settings.load()["character"]))
    win.show()
    shell.wake_on_second_launch(single, win)
    bubble = display.create(anchor=win.frameGeometry, get_settings=settings.load)  # noqa: F841
    brain.start(get_settings=lambda pid="": {"brain": settings.brain_for(pid)}, post=relay.sig.emit)   # brain 只认接法，不认档案
    watcher = comfy.Watcher(settings.load, relay.sig.emit); watcher.start()
    rec = voice.Recorder(settings.voice_settings)
    rec.preload()   # 模型已下载就开机后台加载
    from cuddlepuff import speech
    # 朗读模型：用户数据文件夹里有就用那份；没有就用安装包里带的 <项目>/models（2026-12-12 用户定：MOSS 模型随包带，装完就能念）
    tts_models = settings.path().parent / "models"
    if not speech.engine_installed(tts_models):
        tts_models = Path(__file__).resolve().parents[1] / "models"
    speaker = speech.start(tts_models,  # noqa: F841   把回答念出来
                           voice_for=settings.voice_of, ui_lang=i18n.current, post=relay.sig.emit)
    voices_dir = settings.path().parent / "voices"            # 克隆的声音
    def voice_choices():                                       # 声音菜单：精选几个 + 克隆过的
        return [(c, t(k)) for c, k in speech.CURATED] + speech.list_clones(voices_dir)
    bus.subscribe("ui.set_voice", lambda agent_id, voice: settings.set_voice(agent_id, voice))
    bus.subscribe("ui.set_model", lambda agent_id, config_id, value: settings.set_model(agent_id, config_id, value))
    def text_scale(scale):                                     # 文字大小：存起来，所有窗口当场重画
        settings.set_text_scale(theme.set_scale(scale))
        bus.publish("ui.theme_changed", name=theme.current())
    bus.subscribe("ui.text_scale", text_scale)
    def clone_voice(agent_id):                                 # 克隆声音的小窗口（设置窗口开着时挂在它上面）
        from cuddlepuff.speech import clone
        ready = speech.engine_installed(tts_models)
        clone.open_dialog(QApplication.activeModalWidget() or chat_win, voices_dir, rec.transcribe_segments,
                          on_saved=(lambda code: settings.set_voice(agent_id, code)) if agent_id else None,
                          engine_ready=ready)
    bus.subscribe("ui.clone_voice", clone_voice)
    from cuddlepuff import chat
    chat_win = chat.create(settings.path().parent, recorder=rec,  # noqa: F841   常开的对话窗口（双击桌宠打开）
                           agents=settings.usable_agents,
                           characters=lambda: avatar.list_characters(shell.CHARACTERS), avatar_choices=settings.characters,
                           voice_choices=voice_choices, skill_lib=_skill_lib())
    def snip_ask():   # 框选截图 → 带图的“问一句”
        snip.start(lambda path: bus.publish("ui.open_chat", image=path, text=""))
    bus.subscribe("ui.snip", snip_ask)                                   # 对话窗口左栏的小图标
    bus.subscribe("ui.open_settings", lambda: settings.edit_dialog(win, voice_choices=voice_choices))
    bus.subscribe("ui.set_avatar", lambda agent_id, choice: settings.set_avatar(agent_id, choice))
    def quit_all():                     # 对话窗口左栏的 ⏻：桌宠、对话窗口、托盘一起退出
        for w in QApplication.topLevelWidgets():
            w.hide()
        app.quit()
    bus.subscribe("app.quit", quit_all)
    tray = shell.create_tray(app, win, recorder=rec, extra_actions=[("menu.settings", lambda: settings.edit_dialog(win, voice_choices=voice_choices))])
    snip.register_hotkey(app, snip_ask)
    # ---- 视频彩蛋：连点三下就放；跑完图偶尔放、很久没理它放一次（两次“自己放”至少隔 15 分钟，用户定：不能老出来）----
    from PySide6.QtCore import QTimer
    from cuddlepuff.shell import egg
    eggs = egg.EggPolicy()
    clips_dir = Path(__file__).resolve().parents[1] / "video_clips"
    def play_egg():
        clips = egg.clips_for(clips_dir, settings.load()["character"])
        if clips:
            path = egg.next_clip(clips, settings.path().parent / "egg_state.json", settings.load()["character"])
            bus.publish("avatar.play_clip", path=path)
    bus.subscribe("ui.egg", lambda reason: play_egg() if eggs.on_click3() else None)
    bus.subscribe("task.done", lambda source, summary: play_egg() if eggs.on_task_done() else None)
    for ev in ("brain.ask", "ui.open_chat"):
        bus.subscribe(ev, lambda **_: eggs.touched())
    idle = QTimer(app); idle.setInterval(60_000); idle.timeout.connect(lambda: play_egg() if eggs.on_tick() else None); idle.start()
    from cuddlepuff.sources import hotkey                        # 按住说话（按下录、松开识别，字留在输入框）；改了快捷键重开桌宠生效
    hotkey.register_hold(app, settings.load()["voice"].get("ptt_hotkey") or "Ctrl+Alt+V",
                         lambda: bus.publish("ui.ptt", down=True), lambda: bus.publish("ui.ptt", down=False))

    root = Path(__file__).resolve().parents[1]
    def icon_for(name):
        return str(root / "characters" / name / "icon.png")
    from PySide6.QtGui import QIcon
    tray.setIcon(QIcon(icon_for(settings.load()["character"])))
    bus.subscribe("avatar.set_character", lambda name: tray.setIcon(QIcon(icon_for(name))))
    def remember(name):          # 记住上次选的角色，下次开机还是它
        s = settings.load(); s["character"] = name; settings.save(s)
    bus.subscribe("avatar.set_character", remember)

    def import_skin():                 # 导入形象（2026-12-12）：选文件 → 后台导入（psd-tools 拼图要几秒）→ 换上新形象，用气泡说结果
        from PySide6.QtWidgets import QFileDialog
        f, _ = QFileDialog.getOpenFileName(QApplication.activeWindow() or chat_win, t("skin.pick_title"), "",
                                           "See-through (*.zip *.psd)")
        if not f:
            return
        bus.publish("avatar.say", text=t("skin.importing"))
        def work():
            try:
                cid = avatar.import_skin(f)
            except avatar.SkinImportError as e:
                relay.sig.emit("avatar.say", {"text": t(e.key, **e.kw)}); return
            except Exception as e:     # 坏文件、磁盘满等：说清楚原因，不让桌宠崩
                print(f"[skin] import failed: {e!r}", flush=True)
                relay.sig.emit("avatar.say", {"text": t("skin.err_other", err=str(e)[:120])}); return
            relay.sig.emit("avatar.set_character", {"name": cid})
            relay.sig.emit("avatar.say", {"text": t("skin.done")})
        threading.Thread(target=work, daemon=True).start()
    bus.subscribe("ui.import_skin", import_skin)
    s = settings.load()
    if not s.get("shortcut_done"):  # 第一次运行：桌面建 Cuddlepuff 快捷方式
        shell.ensure_desktop_shortcut(root / "Cuddlepuff.bat", root / "assets" / "cuddlepuff.ico")
        s["shortcut_done"] = True; settings.save(s)  # noqa: F841
    code = app.exec()
    # 退出：先关掉各个 AI 的后台子进程，再整个进程直接结束。
    # （不这样做的话，后台还有线程或子进程没收尾，Python 会卡在退出这一步，桌宠的窗口就一直留在桌面上。）
    try:
        brain.close_acp()
    except Exception:
        pass
    for f in (sys.stdout, sys.stderr):
        try:
            f.flush()
        except Exception:
            pass
    os._exit(code)


if __name__ == "__main__":
    main()
