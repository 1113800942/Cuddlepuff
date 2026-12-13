from cuddlepuff import shell


def test_four_characters_listed():
    assert [n for _, n in shell.CHARACTERS] == ["c_niang", "bao_mei", "g_mummy", "whale_niang", "gemini_niang", "codex_niang", "grok_niang", "mistral_niang", "qwen_niang"]


def test_image_from_mime():
    from PySide6.QtCore import QMimeData, QUrl
    m = QMimeData(); m.setUrls([QUrl.fromLocalFile("C:/a/b.txt"), QUrl.fromLocalFile("C:/a/pic.PNG")])
    assert shell._image_from(m).endswith("pic.PNG")
    m2 = QMimeData(); m2.setUrls([QUrl.fromLocalFile("C:/a/b.txt")])
    assert shell._image_from(m2) == ""


def test_single_instance_second_launch_wakes_first():
    import uuid
    from PySide6.QtCore import QCoreApplication
    from PySide6.QtWidgets import QApplication, QWidget
    from cuddlepuff import bus
    app = QApplication.instance() or QApplication([])
    key = "CuddlepuffTest-" + uuid.uuid4().hex[:8]
    first = shell.claim_single_instance(key)
    assert first is not None
    got = []
    bus.subscribe("app.already_running", lambda: got.append(1))
    w = QWidget()
    shell.wake_on_second_launch(first, w)
    assert shell.claim_single_instance(key) is None      # 第二次启动：不再占通道
    for _ in range(50):
        QCoreApplication.processEvents()
        if got:
            break
    assert got == [1]
    first.close()


def test_tray_menu_small_and_live_language():
    """托盘菜单只留“打开对话、设置、退出”，换语言当场换字；桌宠身上没有右键菜单了。"""
    from PySide6.QtWidgets import QApplication, QWidget
    from cuddlepuff import bus, i18n
    app = QApplication.instance() or QApplication([])
    i18n.set_language("zh")
    w = QWidget()
    tray = shell.create_tray(app, w, extra_actions=[("menu.settings", lambda: None)])
    texts = [a.text() for a in tray._menu.actions() if a.text()]
    assert texts == ["打开对话", "设置…", "退出"]
    bus.publish("ui.language_changed", code=i18n.set_language("en"))
    texts = [a.text() for a in tray._menu.actions() if a.text()]
    assert texts == ["Open chat", "Settings…", "Quit"]


def test_egg_policy_not_every_image():
    """彩蛋：连点三下就放；跑完图要“隔 15 分钟以上”且碰上运气；很久没理它放一次，理过它才会再算。"""
    from cuddlepuff.shell import egg
    clock = {"t": 0.0}
    p = egg.EggPolicy(now=lambda: clock["t"], rnd=lambda: 0.0)       # 运气每次都好：只看时间间隔
    assert p.on_click3()
    assert p.on_task_done()                                           # 第一张：放
    for i in range(40):                                               # 接下来 10 分钟连出 40 张：一张都不放
        clock["t"] += 15; assert not p.on_task_done()
    clock["t"] += 15 * 60; assert p.on_task_done()                    # 过了 15 分钟：可以再放
    lucky_never = egg.EggPolicy(now=lambda: clock["t"], rnd=lambda: 0.9)
    assert not lucky_never.on_task_done()                             # 运气不好：不放
    q = egg.EggPolicy(now=lambda: clock["t"], rnd=lambda: 0.9)
    clock["t"] += 29 * 60; assert not q.on_tick()
    clock["t"] += 2 * 60; assert q.on_tick() and not q.on_tick()      # 很久没理：放一次，不重复
    q.touched(); clock["t"] += 31 * 60; assert q.on_tick()


def test_egg_clips_by_character(tmp_path):
    from cuddlepuff.shell import egg
    for n in ("c_niang_01_a.webp", "c_niang_02_b.webp", "whale_niang_01_c.webp", "c_niang_09_old.mp4"):
        (tmp_path / n).write_bytes(b"x")
    assert [p.split("\\")[-1].split("/")[-1] for p in egg.clips_for(tmp_path, "c_niang")] == ["c_niang_01_a.webp", "c_niang_02_b.webp"]
    assert egg.clips_for(tmp_path, "g_mummy") == []


def test_egg_clips_play_in_turn(tmp_path):
    """彩蛋按顺序轮流放，放完一轮从头再来；记在文件里，重开接着往下；换角色各算各的。"""
    from cuddlepuff.shell import egg
    clips = ["a", "b", "c"]; f = tmp_path / "egg_state.json"
    assert [egg.next_clip(clips, f, "c_niang") for _ in range(5)] == ["a", "b", "c", "a", "b"]
    assert egg.next_clip(["x", "y"], f, "whale_niang") == "x"
    assert egg.next_clip(clips, f, "c_niang") == "c"            # 重开（同一个文件）接着往下
    assert egg.next_clip([], f, "c_niang") is None


def test_egg_plays_transparent_once_and_silent(tmp_path):
    """彩蛋：透明动图在无框透明窗口里放，放完一遍自己关；没有声音（用户 2026-12-12）。"""
    import time
    from pathlib import Path
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QRect, Qt
    from PIL import Image
    from cuddlepuff import bus, display
    app = QApplication.instance() or QApplication([]); bus.reset()
    f = tmp_path / "c_niang_01_t.webp"
    ims = [Image.new("RGBA", (30, 40), (255, 0, 0, 255 if k % 2 else 0)) for k in range(4)]
    ims[0].save(f, save_all=True, append_images=ims[1:], duration=40, loop=0)
    b = display.create(anchor=lambda: QRect(500, 500, 100, 100), get_settings=lambda: {})
    w = b.play_clip(str(f))
    assert w is not None and w.isVisible() and w.testAttribute(Qt.WA_TranslucentBackground) and w.objectName() == "egg"
    gone = []
    w.destroyed.connect(lambda *_: gone.append(1))   # 关掉就删掉（WA_DeleteOnClose）
    end = time.time() + 3
    while time.time() < end and not gone:
        app.processEvents(); time.sleep(0.02)
    assert gone, "plays once, then closes by itself"
    src = (Path(display.__file__)).read_text(encoding="utf-8")
    assert "QAudioOutput" not in src and "QMediaPlayer" not in src, "eggs never make a sound"
