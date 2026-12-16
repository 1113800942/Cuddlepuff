"""对话窗口：问答按顺序留在一个窗口里，一段段显示，存到本机，重开还在；开着时不弹气泡。"""
import json


def _mk(path):
    """有一家能用的 AI（X），默认勾它。"""
    from cuddlepuff import chat
    return chat.create(path, agents=lambda: [{"id": "x", "name": "X", "label": "X"}], default_target=lambda: "x")


def _app():
    from PySide6.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])


def test_chat_keeps_history_and_streams(tmp_path):
    from cuddlepuff import bus, chat
    app = _app(); bus.reset()
    w = _mk(tmp_path)
    seen = []
    bus.subscribe("brain.ask", lambda text, image, **_: seen.append(text))
    w.input.setPlainText("第一问"); w.send()
    assert seen == ["第一问"] and w.busy and w.stop_btn.isVisibleTo(w) and w.stop_btn.isEnabled()
    bus.publish("brain.delta", text="你", agent_id="", turn_id="")
    bus.publish("brain.delta", text="好", agent_id="", turn_id="")
    assert w.live[("", "")].m["text"] == "你好"
    bus.publish("brain.activity", kind="tool", title="List", status="in_progress", agent_id="", turn_id="")
    bus.publish("brain.reply", text="你好", ok=True, login_cmd="", agent_id="", turn_id="")
    assert not w.busy
    w.input.setPlainText("第二问"); w.send(); bus.publish("brain.reply", text="二", ok=True, login_cmd="", agent_id="", turn_id="")
    data = json.loads((tmp_path / "chats" / f"{w.conv['id']}.json").read_text(encoding="utf-8"))["messages"]
    assert [m["text"] for m in data] == ["第一问", "你好", "第二问", "二"]
    assert all(m["time"] > 0 for m in data)
    bus.reset()
    w2 = _mk(tmp_path)                  # 关掉桌宠再开：上次的对话还在
    assert [m["text"] for m in w2.conv["messages"]] == ["第一问", "你好", "第二问", "二"]


def test_chat_permission_and_stop(tmp_path):
    from cuddlepuff import bus, chat
    _app(); bus.reset()
    w = _mk(tmp_path)
    got = []
    bus.subscribe("ui.permission_answer", lambda request_id, option_id: got.append((request_id, option_id)))
    bus.subscribe("brain.stop", lambda: got.append("stop"))
    w.input.setPlainText("删文件"); w.send()
    bus.publish("brain.permission", request_id="r1", title="Delete x", options=[{"id": "ok", "name": "Allow", "kind": "allow_once"}], agent_id="", turn_id="")
    from PySide6.QtWidgets import QPushButton
    btn = next(b for b in w.live[("", "")].perm.findChildren(QPushButton) if b.text() == "Allow")
    btn.click(); w.stop_btn.click()
    assert got == [("r1", "ok"), "stop"]


def test_open_chat_event_and_bubble_quiet(tmp_path):
    from PySide6.QtCore import QRect
    from cuddlepuff import bus, chat, display
    app = _app(); bus.reset()
    b = display.create(lambda: QRect(500, 500, 100, 100))
    w = _mk(tmp_path)
    bus.publish("ui.open_chat", image="", text="预填")
    app.processEvents()
    assert w.isVisible() and w.input.toPlainText() == "预填"
    bus.publish("brain.ask", text="q", image="", targets=[], turn_id="", speak=True, mode="work", lead="")
    bus.publish("brain.reply", text="答", ok=True, login_cmd="", agent_id="", turn_id="")
    assert not b.isVisible()                    # 窗口开着：气泡不弹
    w.hide(); app.processEvents()
    bus.publish("brain.ask", text="q2", image="", targets=[], turn_id="", speak=True, mode="work", lead="")
    bus.publish("brain.reply", text="答2", ok=True, login_cmd="", agent_id="", turn_id="")
    assert b.isVisible()                        # 窗口关了：还是用气泡


def test_attach_files(tmp_path):
    from cuddlepuff import bus, chat
    _app(); bus.reset()
    w = _mk(tmp_path)
    got = []
    bus.subscribe("brain.ask", lambda text, image, **_: got.append((text, image)))
    img = tmp_path / "a.png"; img.write_bytes(b"x"); doc = tmp_path / "b.xlsx"; doc.write_bytes(b"x")
    w.attach([str(img), str(doc)])
    w.input.setPlainText("看看"); w.send()
    assert got[0][1] == str(img) and str(doc) in got[0][0] and not w.files and not w.image


def test_enter_sends_shift_enter_newline(tmp_path):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent
    from cuddlepuff import bus, chat
    app = _app(); bus.reset()
    w = _mk(tmp_path)
    got = []
    bus.subscribe("brain.ask", lambda text, image, **_: got.append(text))
    w.input.setPlainText("a")
    app.sendEvent(w.input, QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.ShiftModifier))
    assert got == [] and w.input.toPlainText().count("\n") == 1
    app.sendEvent(w.input, QKeyEvent(QEvent.KeyPress, Qt.Key_Return, Qt.NoModifier))
    assert len(got) == 1


def test_new_chat_list_and_resume(tmp_path):
    from cuddlepuff import bus, chat
    _app(); bus.reset()
    w = _mk(tmp_path)
    sw = []
    bus.subscribe("chat.switched", lambda history: sw.append(history))
    w.input.setPlainText("旧对话的问题"); w.send(); bus.publish("brain.reply", text="旧答", ok=True, login_cmd="", agent_id="", turn_id="")
    first = w.conv["id"]
    w.new_chat()
    assert sw[-1] == [] and w.conv["messages"] == []
    w.input.setPlainText("新对话"); w.send(); bus.publish("brain.reply", text="新答", ok=True, login_cmd="", agent_id="", turn_id="")
    items = chat.list_convs(tmp_path / "chats")
    assert [i["title"] for i in items] == ["新对话", "旧对话的问题"]      # 最近聊的在前
    w.open_conv(first)
    assert [m["text"] for m in w.conv["messages"]] == ["旧对话的问题", "旧答"]
    assert [(h["role"], h["text"]) for h in sw[-1]] == [("user", "旧对话的问题"), ("agent", "旧答")]


def test_migrate_old_single_file(tmp_path):
    from cuddlepuff import bus, chat
    _app(); bus.reset()
    (tmp_path / "chat_current.json").write_text(json.dumps({"messages": [
        {"role": "user", "text": "以前的", "time": 1}, {"role": "agent", "text": "答", "time": 2}]}), encoding="utf-8")
    w = _mk(tmp_path)
    assert [m["text"] for m in w.conv["messages"]] == ["以前的", "答"] and not (tmp_path / "chat_current.json").exists()


def test_split_code_and_paste(tmp_path):
    from cuddlepuff import bus, chat
    assert chat.split_code("看：\n```python\nprint(1)\n```\n完") == [("text", "看：\n"), ("code", "print(1)"), ("text", "\n完")]
    _app(); bus.reset()
    w = _mk(tmp_path)
    from PySide6.QtCore import QMimeData, QUrl
    from PySide6.QtGui import QImage
    md = QMimeData(); img = QImage(8, 8, QImage.Format_RGB32); img.fill(0); md.setImageData(img)
    assert w.take_mime(md) and w.image.endswith(".png")
    f = tmp_path / "x.zip"; f.write_bytes(b"z")
    md2 = QMimeData(); md2.setUrls([QUrl.fromLocalFile(str(f))])
    assert w.take_mime(md2) and w.files == [str(f)]


def test_brain_recap_after_switch():
    import sys, threading
    from cuddlepuff import brain, bus
    bus.reset()
    py = sys.executable
    s = {"brain": {"mode": "cli", "cli_command": f'"{py}" -c "import sys;print(len(sys.argv[1]))" {{prompt}}', "cli_continue": ""}}
    got, done = [], threading.Event()
    brain.start(lambda: s, lambda e, p: (got.append(p), done.set()) if e == "brain.reply" else None)
    bus.publish("chat.switched", history=[{"role": "user", "text": "很久以前的问题"}, {"role": "agent", "text": "答"}])
    bus.publish("brain.ask", text="hi", image="", targets=[], turn_id="", speak=True, mode="work", lead="")
    assert done.wait(20)
    assert int(got[0]["text"]) > 10           # 前面补上了前情，不只是 "hi"


def test_reply_shows_which_agent(tmp_path):
    from cuddlepuff import bus, chat
    _app(); bus.reset()
    w = _mk(tmp_path)
    w.input.setPlainText("q"); w.send()
    bus.publish("brain.agent", label="Grok · 本机命令行", agent_id="", turn_id="")
    bus.publish("brain.reply", text="a", ok=True, login_cmd="", agent_id="", turn_id="")
    m = w.conv["messages"][-1]
    assert m["agent"] == "Grok · 本机命令行"
    msg = w.list.itemAt(w.list.count() - 2).widget()
    assert msg.who.text().startswith("Grok · 本机命令行 · ")


def test_rail_ticks_and_group_routing(tmp_path):
    """左栏头像：勾一个单聊、勾两个群聊；发出去的 targets 对；两家的回答各进各的格子；[PASS] 那格去掉。"""
    from cuddlepuff import bus, chat
    from PySide6.QtWidgets import QPushButton
    _app(); bus.reset()
    ags = [{"id": "g", "name": "Grok", "label": "Grok · 本机命令行"}, {"id": "c", "name": "Claude", "label": "Claude · API"}]
    w = chat.create(tmp_path, agents=lambda: ags, default_target=lambda: "g")
    asks = []
    bus.subscribe("brain.ask", lambda text, image, targets, turn_id, **_: asks.append((targets, turn_id)))
    assert w.targets() == ["g"] and "Grok" in w.input.placeholderText()
    w.toggle("c")
    assert w.targets() == ["g", "c"] and w.pill.text() == "Grok · Claude"
    w.choose_lead = lambda: (w.set_lead("g"), "g")[1]
    w.input.setPlainText("大家说说"); w.send()
    tg, tid = asks[-1]
    assert tg == ["g", "c"]
    bus.publish("brain.agent", label="Claude · API", agent_id="c", turn_id=tid)
    bus.publish("brain.agent", label="Grok · 本机命令行", agent_id="g", turn_id=tid)
    bus.publish("brain.delta", text="C说", agent_id="c", turn_id=tid)
    bus.publish("brain.delta", text="G说", agent_id="g", turn_id=tid)
    bus.publish("brain.reply", text="C说完", ok=True, login_cmd="", agent_id="c", turn_id=tid)
    assert w.busy                                   # Grok 还没说完
    bus.publish("brain.reply", text="", ok=True, login_cmd="", agent_id="g", turn_id=tid)   # [PASS]
    assert not w.busy
    texts = [(m["role"], m.get("agent", ""), m["text"]) for m in w.conv["messages"]]
    assert texts == [("user", "", "大家说说"), ("agent", "Claude · API", "C说完")]
    w.toggle("g")
    assert w.targets() == ["c"] and "Claude" in w.input.placeholderText()
    bus.reset(); w2 = chat.create(tmp_path, agents=lambda: ags, default_target=lambda: "g")
    assert w2.targets() == ["c"]                    # 每段对话记住勾了谁


def test_group_mode_by_words_lead_asked_and_problem_mark(tmp_path):
    """群聊（2026-12-15）：状态栏只显示不能点；靠话切模式；没领头先问；额度用完头像标红。"""
    from cuddlepuff import bus, chat
    _app(); bus.reset()
    ags = [{"id": "g", "name": "Grok", "label": "Grok"}, {"id": "c", "name": "Claude", "label": "Claude"}]
    w = chat.create(tmp_path, agents=lambda: ags, default_target=lambda: "g")
    asks = []
    bus.subscribe("brain.ask", lambda text, image, targets, turn_id, speak, mode, lead: asks.append((text, mode, lead)))
    assert w.mode_lbl.isHidden()                         # 单聊没有状态栏
    w.toggle("c")
    assert not w.mode_lbl.isHidden() and w.lead() == "" and w.mode_lbl.text() == "执行中"
    w.choose_lead = lambda: ""                           # 没选领头：不发
    w.input.setPlainText("干活"); w.send()
    assert asks == []
    w.choose_lead = lambda: (w.set_lead("c"), "c")[1]
    w.send()
    assert asks[-1] == ("干活", "work", "c") and "★Claude" in w.pill.text()
    w.input.setPlainText("这个方案大家说说看"); w.send()
    assert asks[-1][1:] == ("discuss", "c") and w.mode_lbl.text() == "讨论中"
    w.input.setPlainText("好，就按这个做"); w.send()
    assert asks[-1][1:] == ("work", "c") and w.mode_lbl.text() == "执行中"
    tid = "x1"
    bus.publish("brain.agent", label="Grok", agent_id="g", turn_id=tid)
    bus.publish("brain.reply", text="Error 429: usage limit reached", ok=False, login_cmd="", agent_id="g", turn_id=tid)
    assert w.problems.get("g") == "quota"
    bus.publish("brain.agent", label="Grok", agent_id="g", turn_id="x2")
    bus.publish("brain.reply", text="好了", ok=True, login_cmd="", agent_id="g", turn_id="x2")
    assert "g" not in w.problems
    assert chat.problem_of("connect ECONNREFUSED 127.0.0.1:8081") == "offline" and chat.problem_of("别的错") == ""
    bus.reset(); w2 = chat.create(tmp_path, agents=lambda: ags, default_target=lambda: "g")
    assert w2.mode() == "work" and w2.lead() == "c"      # 跟着这段对话记住


def test_font_size_is_global_and_mute_remembered(tmp_path):
    """A−/A+ 改的是全部窗口的文字大小（发 ui.text_scale，组装处存起来、所有窗口重画）；静音记在对话窗口自己那里。"""
    from cuddlepuff import bus, theme
    _app(); bus.reset(); theme.set_scale(1.0)
    w = _mk(tmp_path)
    got = []
    bus.subscribe("ui.text_scale", lambda scale: (got.append(scale), theme.set_scale(scale)))
    w.zoom_by(1); w.zoom_by(1)
    assert got == [1.1, 1.2]
    w.restyle(); assert "font-size:16px" in w.styleSheet()            # 13px × 1.2
    assert "font-size:17px" in theme.bubble_qss()                       # 气泡也跟着变：14px × 1.2
    w.mute.setChecked(True)
    seen = []
    bus.reset(); bus.subscribe("ui.mute", lambda on: seen.append(on))
    w2 = _mk(tmp_path)
    assert w2.mute.isChecked() and seen == [True]
    theme.set_scale(1.0)

def test_bundled_font_loads():
    """思源黑体随程序带：能加载，字体名对得上样式表里写的。"""
    from PySide6.QtGui import QFontDatabase
    from cuddlepuff import theme
    _app()
    assert theme.FONT_FILE.is_file() and theme.load_fonts()
    assert "Noto Sans SC" in QFontDatabase.families() and "'Noto Sans SC'" in theme.window_qss()


def test_opens_at_latest_message(tmp_path):
    """打开对话窗口停在最新一条，不在最顶上。"""
    import time as _t
    from PySide6.QtWidgets import QApplication
    from cuddlepuff import bus
    app = _app(); bus.reset()
    w = _mk(tmp_path)
    for i in range(40):
        w.input.setPlainText(f"第 {i} 问"); w.send()
        bus.publish("brain.reply", text="答\n" * 5, ok=True, login_cmd="", agent_id="", turn_id="")
    w.hide(); w.area.verticalScrollBar().setValue(0)
    w.show(); end = _t.time() + 1.5
    while _t.time() < end:
        app.processEvents(); _t.sleep(0.02)
    sb = w.area.verticalScrollBar()
    assert sb.maximum() > 0 and sb.value() == sb.maximum()
    w.hide()


def test_reopen_gives_brain_the_old_conversation(tmp_path):
    """桌宠重开：上次那段对话的记录要交给大脑，AI 们才记得前面定的事（用户 2026-12-11 报：重开后大家都忘了）。"""
    from cuddlepuff import bus
    _app(); bus.reset()
    w = _mk(tmp_path)
    w.input.setPlainText("GPT 娘：白色蓬蓬短发"); w.send()
    bus.publish("brain.reply", text="收到，按这个做", ok=True, login_cmd="", agent_id="x", turn_id="")
    w.save(); w.hide()
    got = []
    bus.reset(); bus.subscribe("chat.switched", lambda history: got.append(history))
    _mk(tmp_path)                                    # 重开
    assert got and [m["text"] for m in got[-1]] == ["GPT 娘：白色蓬蓬短发", "收到，按这个做"]


def test_follows_new_answers_unless_user_scrolled_up(tmp_path):
    """回答到了自动往下走（用户报：回答出来窗口不动，要自己拖）；用户自己往上翻时不打扰。"""
    import time as _t
    from cuddlepuff import bus
    app = _app(); bus.reset()
    w = _mk(tmp_path); w.show()
    def pump(sec=0.4):
        end = _t.time() + sec
        while _t.time() < end:
            app.processEvents(); _t.sleep(0.01)
    sb = w.area.verticalScrollBar()
    for i in range(6):
        w.input.setPlainText(f"问 {i}"); w.send(); pump(0.1)
        bus.publish("brain.reply", text="很长的回答\n" * 30, ok=True, login_cmd="", agent_id="", turn_id=""); pump()
        assert sb.value() == sb.maximum()
    assert sb.maximum() > 0
    sb.setValue(0); pump(0.1)                                     # 用户往上翻
    bus.publish("brain.reply", text="又一段\n" * 30, ok=True, login_cmd="", agent_id="x", turn_id="t"); pump()
    assert sb.value() == 0
    w.hide()


def test_local_images_shown_even_when_only_linked(tmp_path):
    """用户报：上一轮 Codex 写成图片的显示了，这一轮只写成链接的没图、点了也打不开。
    现在本机图片不管写成图片还是链接都显示缩略图，链接改成 file:/// 点了能打开。"""
    from PySide6.QtGui import QImage
    from PySide6.QtWidgets import QPushButton
    from cuddlepuff import bus, chat
    img = tmp_path / "gpt_niang.png"
    q = QImage(600, 600, QImage.Format_RGB32); q.fill(0xFF88CC88); q.save(str(img))
    posix = img.as_posix()
    text, imgs, _ = chat.local_media(f"新版好了：[查看原图](</{posix}>)")
    assert imgs == [str(img)] and "file:///" in text and "</" not in text
    text2, imgs2, _ = chat.local_media(f"![GPT 娘](</{posix}>) 另见 {img}")
    assert imgs2 == [str(img)] and "![" not in text2
    assert chat.local_media("看 [网页](https://example.com)") == ("看 [网页](https://example.com)", [], [])
    plan = tmp_path / "PLAN_gpt_20261211_001.zip"; plan.write_bytes(b"PK")
    _, _, files = chat.local_media(f"计划包在 {plan} ，另一份 [这里](</{plan.as_posix()}>)")
    assert files == [str(plan)]
    _app(); bus.reset()
    w = _mk(tmp_path / "d")
    w.input.setPlainText("跑"); w.send()
    bus.publish("brain.reply", text=f"好了：[查看原图](</{posix}>)", ok=True, login_cmd="", agent_id="", turn_id="")
    thumbs = [b for b in w.findChildren(QPushButton) if b.toolTip() == str(img)]
    assert thumbs and thumbs[0].iconSize().width() == 320
    from cuddlepuff.i18n import t
    names = [b.text() for b in w.findChildren(QPushButton)]
    assert t("chat.open_file") in names and t("chat.open_folder") in names


def test_push_to_talk_records_and_sends(tmp_path):
    """按住说话：按下开始录，松开停下、听字，字留在输入框里（🎤 也一样），用户核对后自己发。"""
    from cuddlepuff import bus, chat
    _app(); bus.reset()

    class Rec:
        recording = False
        def start(self): self.recording = True
        def stop(self, on_text, on_error): self.recording = False; on_text("帮我跑一张图")
    rec = Rec()
    w = chat.create(tmp_path, recorder=rec, agents=lambda: [{"id": "x", "name": "X", "label": "X"}], default_target=lambda: "x")
    asked = []
    bus.subscribe("brain.ask", lambda text, image, **_: asked.append(text))
    bus.publish("ui.ptt", down=True)
    assert rec.recording and w.isVisible()
    bus.publish("ui.ptt", down=False)
    assert not rec.recording and asked == [] and w.input.toPlainText() == "帮我跑一张图"   # 字留在输入框，核对后自己发
    w.hide()


def test_send_image_without_text(tmp_path):
    """用户报：截图贴进框里、没打字，点发送没反应。现在只有图也能发。"""
    from cuddlepuff import bus
    from cuddlepuff.i18n import t
    _app(); bus.reset()
    w = _mk(tmp_path)
    asked = []
    bus.subscribe("brain.ask", lambda text, image, **_: asked.append((text, image)))
    w.set_image(str(tmp_path / "shot.png")); w.send()
    assert asked == [(t("chat.image_only"), str(tmp_path / "shot.png"))] and not w.image



def test_avatar_menu_model_submenu(tmp_path):
    """右键头像：没问过就去问；问到了列出“模型”，点一下发 ui.set_model。"""
    from cuddlepuff import bus
    _app(); bus.reset()
    w = _mk(tmp_path)
    asked, sets = [], []
    bus.subscribe("ui.list_models", lambda agent_id: asked.append(agent_id))
    bus.subscribe("ui.set_model", lambda agent_id, config_id, value: sets.append((agent_id, config_id, value)))
    from PySide6.QtWidgets import QMenu
    m = QMenu(); w.model_menu(m, "x"); assert asked == ["x"]
    bus.publish("brain.models", agent_id="x", options=[{"id": "model", "name": "Model", "category": "model",
                                                           "current": "a", "choices": [["a", "A"], ["b", "B"]]}])
    m = QMenu(); w.model_menu(m, "x")
    sub = [a.menu() for a in m.actions() if a.menu()][0]
    acts = sub.actions(); assert [a.text() for a in acts] == ["A", "B"] and acts[0].isChecked()
    acts[1].trigger(); assert sets == [("x", "model", "b")] and w.models["x"][0]["current"] == "b"


def test_chat_list_scrolls_and_deletes(tmp_path, monkeypatch):
    """对话列表多了：弹出的小窗能上下滚（全部列出来，不再只显示前 40 个），每行有删除；删掉的挪进 _deleted 能找回（2026-12-11 用户要求）。"""
    from PySide6.QtWidgets import QApplication, QScrollArea, QPushButton, QMessageBox
    from cuddlepuff import bus, chat
    app = QApplication.instance() or QApplication([]); bus.reset()
    folder = tmp_path / "chats"
    for i in range(60):
        c = chat.new_conversation(); c["id"] = f"c{i:02d}"; c["updated"] = 1000 + i
        c["messages"] = [{"role": "user", "text": f"question {i}", "time": 1000 + i}]
        chat.save_conv(folder, c)
    w = _mk(tmp_path); w.show(); app.processEvents()
    w.show_list(); app.processEvents()
    pop = w._list_pop
    assert pop.findChild(QScrollArea) is not None
    rows = [b for b in pop.findChildren(QPushButton) if b.objectName() == "listrow"]
    assert len(rows) == 60
    monkeypatch.setattr(QMessageBox, "exec", lambda self: [b for b in self.buttons() if self.buttonRole(b) == QMessageBox.YesRole][0].click())
    dels = [b for b in pop.findChildren(QPushButton) if b.text() == "🗑"]
    dels[0].click(); app.processEvents(); app.processEvents()
    assert not (folder / "c59.json").exists() and (folder / "_deleted" / "c59.json").exists()
    assert len(chat.list_convs(folder)) == 59


def test_stop_button_always_there_and_works_while_reading(tmp_path):
    """回复都出完了、语音还在念：停止按钮照样能按，一按发 brain.stop；什么都没在进行时按钮变灰但还在。"""
    from cuddlepuff import bus
    _app(); bus.reset()
    w = _mk(tmp_path)
    stops = []
    bus.subscribe("brain.stop", lambda: stops.append(1))
    assert w.stop_btn.isVisibleTo(w) and not w.stop_btn.isEnabled()          # 空闲：在，但灰
    w.input.setPlainText("大家好"); w.send()
    for a in ("a", "b"):
        bus.publish("brain.delta", text="你好", agent_id=a, turn_id="t1")
    bus.publish("speech.speaking", agent_id="a", turn_id="t1", on=True, text="")
    for a in ("a", "b"):
        bus.publish("brain.reply", text="你好", ok=True, login_cmd="", agent_id=a, turn_id="t1")
    assert not w.busy and w.stop_btn.isEnabled()                              # 文字出完了，还在念：能按
    w.stop_btn.click()
    assert stops == [1]
    bus.publish("speech.speaking", agent_id="a", turn_id="t1", on=False, text="")      # 朗读停了
    assert w.stop_btn.isVisibleTo(w) and not w.stop_btn.isEnabled()


def test_comfy_error_explained_by_ticked_ais_quietly_or_offered(tmp_path):
    """ComfyUI 出错（用户 2026-12-12）：侧边栏勾了谁就找谁分析、回答不念；一个都没勾就不找 AI，报错气泡出“让 AI 分析”按钮，
    点了打开对话窗口、报错填进输入框（不自动发）；新对话不再自动勾第一个 AI。"""
    from PySide6.QtWidgets import QApplication
    from PySide6.QtCore import QRect
    from cuddlepuff import bus, chat, display
    QApplication.instance() or QApplication([]); bus.reset()
    asks, offers = [], []
    bus.subscribe("brain.ask", lambda text, image, targets, turn_id, speak, **_: asks.append((targets, speak)))
    bus.subscribe("ui.explain_offer", lambda text: offers.append(text))
    w = chat.create(tmp_path, agents=lambda: [{"id": "a", "name": "A", "label": "A"}, {"id": "b", "name": "B", "label": "B"}])
    b = display.create(anchor=lambda: QRect(500, 500, 100, 100), get_settings=lambda: {"comfy": {"explain_errors": True}})
    assert w.targets() == [], "a new conversation ticks nobody (settings' 'in use' card no longer decides)"
    bus.publish("task.error", source="comfy", message="boom", log_tail="trace")
    assert asks == [] and len(offers) == 1 and b.explain.isVisibleTo(b)
    b.explain.click()
    assert "boom" in w.input.toPlainText() and asks == [], "the error is put in the input box, not sent"
    w.input.clear(); w.toggle("b")
    bus.publish("task.error", source="comfy", message="boom2", log_tail="trace")
    assert asks == [(["b"], False)], "ticked AI is asked, and its answer is not read aloud"


def test_long_unbroken_text_never_needs_sideways_scroll(tmp_path):
    """2026-12-14 用户：回复里有长路径、长网址时要强制换行，不用拖横向滑块；写的过程中和写完后都一样，文字不许被切掉。"""
    import time
    from cuddlepuff import bus
    from cuddlepuff.chat.textview import WrapText
    app = _app(); bus.reset(); w = _mk(tmp_path); w.resize(540, 660); w.show()
    def pump():
        end = time.time() + 0.3
        while time.time() < end:
            app.processEvents()
    long = "D:\\" + "very_long_folder_name" * 9 + ".zip"
    text = f"路径 {long}\n\n- https://example.com/{'a1' * 120}\n\n| a | b |\n|---|---|\n| {long} | x |\n\n```\n{long}\n```\n完"
    def check():
        pump()
        assert w.area.horizontalScrollBar().maximum() == 0
        for lb in w.area.findChildren(WrapText):
            if lb.isVisible():
                assert lb.document().size().width() <= lb.viewport().width() + 1
                assert lb.document().size().height() <= lb.viewport().height() + 1
    w.input.setPlainText(long); w.send()
    bus.publish("brain.delta", text=text, agent_id="", turn_id=""); check()
    bus.publish("brain.activity", kind="tool", title=long, status="in_progress", agent_id="", turn_id=""); check()
    bus.publish("brain.permission", request_id="1", title=long, options=[], agent_id="", turn_id=""); check()
    bus.publish("brain.reply", text=text, ok=True, login_cmd="", agent_id="", turn_id=""); check()
    w.resize(900, 700); check(); w.resize(540, 660); check()
    w.close()


def test_input_box_grows_and_shrinks(tmp_path):
    """2026-12-14 用户：输入框太矮。空着就有 4 行高，字多了自动长高，到窗口四成为止，清空后缩回。"""
    from cuddlepuff import bus
    app = _app(); bus.reset(); w = _mk(tmp_path); w.resize(700, 900); w.show(); app.processEvents()
    line = w.input.fontMetrics().lineSpacing(); low = w.input.height()
    assert w.input.viewport().height() >= 4 * line
    w.input.setPlainText("\n".join("行" for _ in range(8))); app.processEvents()
    assert w.input.height() > low and w.input.verticalScrollBar().maximum() == 0      # 8 行全看得到
    w.input.setPlainText("长" * 400); app.processEvents()
    assert w.input.height() > low                                                     # 自动换行的也算
    w.input.setPlainText("\n".join("行" for _ in range(80))); app.processEvents()
    assert w.input.height() <= w.height() * 0.4 + 1 and w.input.verticalScrollBar().maximum() > 0
    w.input.clear(); app.processEvents()
    assert w.input.height() == low
    w.close()
