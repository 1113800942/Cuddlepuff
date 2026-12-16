"""朗读：一句一句念、群聊排队、用户开口就停、静音只是不出声（文字照常）。不真的出声：换掉合成和播放。"""
import time


def _sp():
    from cuddlepuff import bus, speech
    bus.reset()
    sp = speech.start(None, system_voice=False)
    said = []

    class FakeEngine:                     # 只换引擎：记下念了什么、用哪个声音（自带声音名或参考录音文件名）
        def synth(self, text, lang, ref_wav=None, builtin=None):
            said.append((text, builtin if ref_wav is None else ref_wav.name))
            return [0.0], 48000
    sp.engine = FakeEngine(); sp._play = lambda samples, rate: time.sleep(0.05)
    return bus, sp, said


def speech_default():
    from cuddlepuff import speech
    return speech.DEFAULT_BUILTIN


def _wait(cond, sec=3):
    end = time.time() + sec
    while time.time() < end and not cond():
        time.sleep(0.02)


def test_split_and_clean():
    from cuddlepuff import speech
    done, tail = speech.split_sentences("你好。今天跑完了！还有")
    assert done == ["你好。", "今天跑完了！"] and tail == "还有"
    assert "print" not in speech.clean_for_speech("看：\n```py\nprint(1)\n```\n**好**")
    assert speech.lang_of("こんにちは") == "ja" and speech.lang_of("你好") == "zh"
    assert speech.lang_of("Bonjour", "fr") == "fr" and speech.lang_of("Hello", "zh") == "en"


def test_reads_as_it_streams_with_default_voice():
    bus, sp, said = _sp()
    bus.publish("brain.delta", text="第一句。第二", agent_id="a", turn_id="1")
    _wait(lambda: said)
    assert said[0] == ("第一句。", speech_default())  # 写出一句就念；默认声音
    bus.publish("brain.reply", text="第一句。第二句", ok=True, login_cmd="", agent_id="a", turn_id="1")
    _wait(lambda: len(said) >= 2)
    assert said[1][0] == "第二句"


def test_group_queue_in_order_and_pass_skipped():
    bus, sp, said = _sp()
    bus.publish("brain.delta", text="A1。", agent_id="a", turn_id="1")
    bus.publish("brain.delta", text="B1。", agent_id="b", turn_id="1")
    bus.publish("brain.reply", text="", ok=True, login_cmd="", agent_id="c", turn_id="1")   # 没话说：不念
    bus.publish("brain.delta", text="A2。", agent_id="a", turn_id="1")
    bus.publish("brain.reply", text="A1。A2。", ok=True, login_cmd="", agent_id="a", turn_id="1")
    bus.publish("brain.reply", text="B1。", ok=True, login_cmd="", agent_id="b", turn_id="1")
    _wait(lambda: len(said) >= 3)
    assert [x[0] for x in said] == ["A1。", "A2。", "B1。"]   # 一家念完再下一家


def test_user_speaks_stops_reading():
    bus, sp, said = _sp()
    sp._play = lambda samples, rate: time.sleep(0.3)
    bus.publish("brain.delta", text="一。二。三。四。", agent_id="a", turn_id="1")
    _wait(lambda: said)
    bus.publish("brain.ask", text="停一下", image="", targets=[], turn_id="2", speak=True, mode="work", lead="")
    time.sleep(0.8)
    assert len(said) <= 2


def test_mute_only_silences_speech():
    bus, sp, said = _sp()
    bus.publish("ui.mute", on=True)
    bus.publish("brain.reply", text="静音时不念。", ok=True, login_cmd="", agent_id="a", turn_id="1")
    time.sleep(0.5)
    assert said == []
    bus.publish("ui.mute", on=False)
    bus.publish("brain.reply", text="又能念了。", ok=True, login_cmd="", agent_id="a", turn_id="2")
    _wait(lambda: said)
    assert said[0][0] == "又能念了。"


def test_chat_mute_button_keeps_text(tmp_path):
    from PySide6.QtWidgets import QApplication
    from cuddlepuff import bus, chat
    QApplication.instance() or QApplication([]); bus.reset()
    got = []
    bus.subscribe("ui.mute", lambda on: got.append(on))
    w = chat.create(tmp_path, agents=lambda: [{"id": "x", "name": "X", "label": "X"}], default_target=lambda: "x")
    w.mute.setChecked(True)
    assert got == [True]
    w.input.setPlainText("问"); w.send()
    bus.publish("brain.reply", text="文字照常", ok=True, login_cmd="", agent_id="", turn_id="")
    assert "文字照常" in json.dumps(w.conv, ensure_ascii=False)


import json  # noqa: E402


def test_marks_which_answer_is_being_read():
    bus, sp, said = _sp()
    marks = []
    # 只看这一问（m1）：前面几条测试的朗读员线程可能还在发自己的事件
    bus.subscribe("speech.speaking", lambda agent_id, turn_id, on, text="": marks.append((agent_id, on)) if turn_id == "m1" else None)
    bus.publish("brain.reply", text="A 说。", ok=True, login_cmd="", agent_id="a", turn_id="m1")
    bus.publish("brain.reply", text="B 说。", ok=True, login_cmd="", agent_id="b", turn_id="m1")
    _wait(lambda: ("b", False) in marks)
    assert marks == [("a", True), ("a", False), ("b", True), ("b", False)]


def test_chat_highlights_read_answer(tmp_path):
    from PySide6.QtWidgets import QApplication
    from cuddlepuff import bus, chat
    QApplication.instance() or QApplication([]); bus.reset()
    w = chat.create(tmp_path, agents=lambda: [{"id": "x", "name": "X", "label": "X"}], default_target=lambda: "x")
    w.input.setPlainText("问"); w.send()
    bus.publish("brain.reply", text="答", ok=True, login_cmd="", agent_id="x", turn_id="9")
    bus.publish("speech.speaking", agent_id="x", turn_id="9", on=True, text="答")
    assert w.frames[("x", "9")][-1].property("reading") is True
    bus.publish("speech.speaking", agent_id="x", turn_id="9", on=False, text="")
    assert w.frames[("x", "9")][-1].property("reading") is False


def test_acronyms_spelled_and_voice_routing():
    from cuddlepuff import speech
    assert speech.spell_acronyms("Codex 把 GPT娘 和 AI 放一起") == "Codex 把 G P T娘 和 A I 放一起"
    bus, sp, said = _sp()
    assert sp.synth("你好", "zh", "k:70")[2].startswith("moss " + speech.DEFAULT_BUILTIN)   # 旧的 Kokoro 代号按默认念
    assert sp.synth("Hello", "en", "b:Adam")[2].startswith("moss Adam")
    assert sp.synth("Hello", "en", "")[2].startswith("moss " + speech.DEFAULT_BUILTIN)
    assert sp.synth("Bonjour", "fr", "")[2].startswith("moss " + speech.DEFAULT_BUILTIN)    # 法语也是 MOSS 念
    assert sp.synth("你好", "zh", "clone:/no/such") == "skip"      # 克隆的声音用不了：不悄悄换人，跳过并提示（2026-12-11 改）
    assert sp.synth("Xin chào", "vi", "") is None                  # MOSS 不会的语言：交给系统朗读


def test_preview_uses_chosen_voice_and_clone_list(tmp_path):
    import json as _j
    from cuddlepuff import speech
    bus, sp, said = _sp()
    bus.publish("speech.preview", voice="b:Adam")
    _wait(lambda: said)
    assert said[0][1] == "Adam"
    (tmp_path / "v1").mkdir(); (tmp_path / "v1" / "ref.wav").write_bytes(b"x")
    (tmp_path / "v1" / "voice.json").write_text(_j.dumps({"name": "Mine", "text": "hi"}), encoding="utf-8")
    (tmp_path / "broken").mkdir()
    assert speech.list_clones(tmp_path) == [("clone:" + str(tmp_path / "v1"), "Mine")]
    assert speech.CURATED[0][0] == ""          # 菜单第一个就是默认声音


def test_clone_dialog_saves_voice(tmp_path, monkeypatch):
    """克隆小窗口：选录音 → 自动听字 → 起名 → 保存成 voices/<文件夹>/ref.wav + voice.json；试听用的临时声音不留。"""
    import numpy as np, time as _t
    from PySide6.QtWidgets import QApplication, QFileDialog, QPushButton, QPlainTextEdit
    from cuddlepuff import bus, speech
    from cuddlepuff.i18n import t
    from cuddlepuff.speech import clone
    app = QApplication.instance() or QApplication([]); bus.reset()
    src = tmp_path / "my_voice.wav"
    speech.save_clone(tmp_path / "srcdir", "x", (0.2 * np.sin(np.arange(24000 * 6) / 20)).astype("float32"), 24000, "x")
    (tmp_path / "srcdir" / "ref.wav").replace(src)
    x = speech.load_audio(src, 16000)
    assert abs(len(x) - 16000 * 6) < 400
    monkeypatch.setattr(QFileDialog, "getOpenFileName", lambda *a, **k: (str(src), ""))
    saved, changed, previews = [], [], []
    bus.subscribe("voices.changed", lambda: changed.append(1))
    bus.subscribe("speech.preview", lambda voice: previews.append(voice))
    # 识别结果：开头 0.5–2.5 秒一句、2.6–5.0 秒一句；第三句超过 12 秒以外（不该被选进来）
    segs = [(0.5, 2.5, "你好，"), (2.6, 5.0, "这是我的声音。")]
    dlg = clone.open_dialog(None, tmp_path / "voices", lambda a: ("zh", segs), on_saved=saved.append)
    btn = {b.text(): b for b in dlg.findChildren(QPushButton)}
    btn[t("clone.pick")].click()
    end = _t.time() + 3
    while _t.time() < end and not dlg.findChild(QPlainTextEdit).toPlainText():
        app.processEvents(); _t.sleep(0.02)
    assert dlg.findChild(QPlainTextEdit).toPlainText() == "你好，这是我的声音。"
    btn[t("clone.preview")].click()
    import wave
    with wave.open(str(tmp_path / "voices" / speech.DRAFT / "ref.wav")) as w:   # 录音截成和文字对齐的那几句：0.4–5.15 秒
        assert abs(w.getnframes() / w.getframerate() - 4.75) < 0.05
    assert previews and previews[0].endswith(speech.DRAFT) and (tmp_path / "voices" / speech.DRAFT / "ref.wav").is_file()
    btn[t("clone.save")].click()
    assert saved and changed and not (tmp_path / "voices" / speech.DRAFT).exists()
    folder = saved[0][6:]
    assert speech.list_clones(tmp_path / "voices") == [(saved[0], "my_voice")]
    assert (Path(folder) / "ref.wav").is_file()


from pathlib import Path  # noqa: E402


def test_preview_plays_even_when_muted(tmp_path):
    """静音只管 AI 的回答；用户自己点的试听照样要出声（2026-12-11 用户：克隆窗口点试听没反应，当时桌宠是静音）。"""
    from cuddlepuff import speech
    played = []
    sp = speech.Speaker(tmp_path, muted=True, post=lambda *a: None)
    sp.synth = lambda sentence, lang, voice: ([0.0] * 2400, 24000, "fake")
    class FakeStream:                                  # 不替换 _play：真正走一遍播放循环（上次漏在这里）
        def write(self, chunk): played.append(len(chunk))
        def close(self): pass
    sp._open_stream = lambda: FakeStream()
    sp.rate = 24000
    sp._silence = lambda *a: None
    sp.preview("", "hello there")
    import time
    for _ in range(50):
        if played: break
        time.sleep(0.05)
    assert played, "muted pet must still play a preview the user asked for"
    time.sleep(0.3)
    n = len(played)
    sp.finish("a1", "m1", "AI answer.")
    time.sleep(0.4)
    assert len(played) == n, "AI answers stay silent while muted"


def test_pick_reference_keeps_whole_sentences():
    """参考录音只留开头完整的句子（≤12 秒），文字和录音对齐；太短不要。"""
    from cuddlepuff import speech
    segs = [(0.0, 4.0, "storage that could reshape cities."), (4.0, 8.0, "I'm here to help."), (8.0, 11.9, "Let me tell you."), (11.9, 16.5, "Ask me anything.")]
    a, b, txt = speech.pick_reference(segs)
    assert a == 0.0 and abs(b - 12.05) < 1e-6 and txt == "storage that could reshape cities. I'm here to help. Let me tell you."
    assert speech.pick_reference([(0.0, 1.5, "hi")]) is None
    assert speech.pick_reference([(1.0, 3.0, "你好，"), (3.0, 5.0, "我是小鲸。")])[2] == "你好，我是小鲸。"


def test_level_evens_out_loudness():
    """每句音量统一：小声的放大、大声的压小，峰值不过 0.95。"""
    import numpy as np
    from cuddlepuff import speech
    quiet = 0.01 * np.sin(np.arange(24000) / 10); loud = 0.9 * np.sin(np.arange(24000) / 10)
    rq, rl = (float(np.sqrt(np.mean(speech.level(x) ** 2))) for x in (quiet, loud))
    assert abs(rq - rl) < 0.01 and abs(rq - speech.TARGET_RMS) < 0.01
    assert np.max(np.abs(speech.level(np.r_[np.zeros(24000), [1.0]]))) <= 0.95


def test_clone_failure_is_not_silently_swapped(tmp_path):
    """克隆的声音用不了：不再悄悄换成默认声音（用户听到中间换了个人），这句跳过并提示一次。"""
    from cuddlepuff import speech
    posted = []
    sp = speech.Speaker(tmp_path, post=lambda ev, payload: posted.append(ev))
    sp.engine = False                                  # 模型没装上
    assert sp.synth("你好。", "zh", "clone:" + str(tmp_path / "nope")) == "skip"
    assert sp.synth("再来一句。", "zh", "clone:" + str(tmp_path / "nope")) == "skip"
    assert posted.count("speech.problem") == 1


def test_zh_numbers_read_in_chinese():
    """克隆声音（ZipVoice）把中文句子里的数字念成英文：先改成中文读法（2026-12-11 实测“20”被念成 twenty）。"""
    from cuddlepuff.speech import zh_numbers
    assert zh_numbers("我有20个苹果，12月13日见。") == "我有二十个苹果，十二月十三日见。"
    assert zh_numbers("2027年") == "二零二七年"
    assert zh_numbers("增长了3.5%") == "增长了百分之三点五"
    assert zh_numbers("105人，12000元，10001") == "一百零五人，一万二千元，一万零一"
    assert zh_numbers("以213票对208票") == "以二百一十三票对二百零八票"


def test_clone_uses_matching_language_reference(tmp_path):
    """同一个声音配中英两段录音：念英文用英文那段，念中文用中文那段（中文录音念英文会跑偏像换了个人，2026-12-11 用户试听发现）。"""
    import numpy as np
    from cuddlepuff import speech
    zh = np.zeros(24000, "float32"); en = np.ones(12000, "float32") * 0.1
    speech.save_clone(tmp_path / "v", "Liora", zh, 24000, "我来找今天的要闻。", ("en", en, 24000, "Here is the news."))
    sp = speech.Speaker(tmp_path, post=lambda *a: None)
    seen = []
    class Fake:
        def synth(self, text, lang, ref_wav=None, builtin=None):
            seen.append(ref_wav.name)
            return [0.1] * 100, 48000
    sp.engine = Fake()
    sp.synth("Hello there.", "en", "clone:" + str(tmp_path / "v"))
    sp.synth("你好。", "zh", "clone:" + str(tmp_path / "v"))
    sp.synth("Bonjour.", "fr", "clone:" + str(tmp_path / "v"))     # 外语没有专门录音：用英文那段（测试里最像）
    assert seen == ["ref_en.wav", "ref.wav", "ref_en.wav"]
    speech.save_clone(tmp_path / "v", "Liora", zh, 24000, "我来找今天的要闻。")   # 再存一次不带英文：旧的英文录音要清掉
    assert not (tmp_path / "v" / "ref_en.wav").exists()


def test_group_rounds_do_not_cut_earlier_answer(tmp_path):
    """群聊几轮用同一个 turn_id：第二轮这家 [PASS]（空回答）不能把它第一轮还没念完的句子清掉；第二轮再说话排在后面（用户：第一个念一半被第二个抢了）。"""
    import threading, time
    from cuddlepuff import speech
    spoken, go = [], threading.Event()
    sp = speech.Speaker(tmp_path, post=lambda *a: None)
    def synth(sentence, lang, voice):
        go.wait(5)                                   # 第一句卡住：等后面几轮的事件都到了再往下念（模拟念得比聊得慢）
        spoken.append(sentence); return [0.0] * 10, 24000, "fake"
    sp.synth = synth; sp._play = lambda samples, rate: None; sp._silence = lambda *a: None
    sp.feed("A", "t1", "甲一。甲二。甲三。")
    sp.finish("A", "t1", "甲一。甲二。甲三。")
    sp.finish("B", "t1", "乙一。乙二。")
    sp.finish("A", "t1", "")                           # 第二轮：A 说 [PASS]
    sp.feed("B", "t1", "乙三。"); sp.finish("B", "t1", "乙三。")   # 第二轮：B 又说一句
    go.set()
    for _ in range(200):
        if len(spoken) >= 6: break
        time.sleep(0.02)
    assert spoken == ["甲一。", "甲二。", "甲三。", "乙一。", "乙二。", "乙三。"]


def test_frame_cap_grows_with_text():
    """每段最多几帧：跟字数走（防句尾乱话），中文按字、英文按字母。"""
    from cuddlepuff.speech.engine_moss import frame_cap
    assert frame_cap("你好。") < frame_cap("今天天气真不错，我们一起出去走走吧。") < 375
    # 测试里这句正常念 3.2 秒（40 帧），句尾乱话那次 11.3 秒（141 帧）：上限要在两者之间
    assert 80 <= frame_cap("Good morning! I hope you slept well, let's get started.") <= 120


def test_engine_not_installed_falls_back_to_system_voice(tmp_path):
    """模型文件夹里没有 MOSS：自带声音交给系统朗读（None），不报错。"""
    from cuddlepuff import speech
    sp = speech.Speaker(tmp_path, post=lambda *a: None)
    assert speech.engine_installed(tmp_path) is False
    assert sp.synth("你好。", "zh", "") is None


def test_moss_real_model_if_present():
    """有真模型时（设 CUDDLEPUFF_MOSS_MODELS 指向含 moss-tts-nano 的文件夹）：真念一句，长度合理。没有就跳过。"""
    import os, pytest
    from cuddlepuff import speech
    root = os.environ.get("CUDDLEPUFF_MOSS_MODELS", "")
    if not root or not speech.engine_installed(root):
        pytest.skip("MOSS model not available")
    eng = speech.MossEngine(root, speech.load_audio)
    x, rate = eng.synth("你好，很高兴认识你。", "zh", builtin=speech.DEFAULT_BUILTIN)
    assert rate == 48000 and 1.0 < len(x) / rate < 8.0


def test_tempo_faster_same_pitch():
    """语速加快 1.15 倍：时长变成约 0.87，音调不变（220 Hz 的音加快后还是 220 Hz）。"""
    import numpy as np
    from cuddlepuff import speech
    rate = 48000
    x = (0.3 * np.sin(2 * np.pi * 220 * np.arange(rate * 2) / rate)).astype("float32")
    y = speech.tempo(x, rate, 1.15)
    assert abs(len(y) / len(x) - 1 / 1.15) < 0.01
    mid = y[rate // 4: -rate // 4]
    f = np.argmax(np.abs(np.fft.rfft(mid * np.hanning(len(mid))))) * rate / len(mid)
    assert abs(f - 220) < 3
    assert speech.tempo(x, rate, 1.0) is not None and len(speech.tempo(x, rate, 1.0)) == len(x)


def test_speed_only_builtin_and_only_when_slow(tmp_path):
    """语速：自带声音念慢了才加快（最多 SPEED 倍），本来就快的不动；克隆的声音一律不加快（保持本人节奏，用户 2026-12-12）。"""
    import numpy as np
    from cuddlepuff import speech
    rate = 48000
    tone = lambda sec: (0.3 * np.sin(np.arange(int(rate * sec)) / 7)).astype("float32")
    text = "今天天气真不错，我们一起出去走走吧。"                     # 15 个字：正常约 2.8 秒
    assert speech.speed_factor(text, tone(4.5), rate) == speech.SPEED   # 很慢：按最多加快
    assert speech.speed_factor(text, tone(2.0), rate) == 1.0            # 本来就快：不动
    assert 1.0 < speech.speed_factor(text, tone(3.1), rate) < speech.SPEED
    speech.save_clone(tmp_path / "v", "Liora", np.zeros(24000, "float32"), 24000, "x")
    sp = speech.Speaker(tmp_path, post=lambda *a: None)
    class Slow:
        def synth(self, text, lang, ref_wav=None, builtin=None):
            return tone(4.5), rate
    sp.engine = Slow()
    built = sp.synth(text, "zh", "b:Adam")
    clone = sp.synth(text, "zh", "clone:" + str(tmp_path / "v"))
    assert len(built[0]) < len(tone(4.5)) * 0.9 and "x1.15" in built[2]
    assert len(clone[0]) == len(tone(4.5))


def test_group_rounds_highlight_the_answer_being_read(tmp_path):
    """群聊接着聊几轮（同一个 turn_id，同一家好几格）：亮的是正在念的那一格，不是最新那格（2026-12-12 用户：后面几个不亮）。"""
    from PySide6.QtWidgets import QApplication
    from cuddlepuff import bus, chat
    QApplication.instance() or QApplication([]); bus.reset()
    w = chat.create(tmp_path, agents=lambda: [{"id": "x", "name": "X", "label": "X"}], default_target=lambda: "x")
    w.input.setPlainText("问"); w.send()
    bus.publish("brain.reply", text="第一轮我先说。", ok=True, login_cmd="", agent_id="x", turn_id="g1")
    bus.publish("brain.reply", text="第二轮我再补一句。", ok=True, login_cmd="", agent_id="x", turn_id="g1")
    first, second = w.frames[("x", "g1")]
    bus.publish("speech.speaking", agent_id="x", turn_id="g1", on=True, text="第一轮我先说。")
    assert first.property("reading") is True and second.property("reading") is not True
    bus.publish("speech.speaking", agent_id="x", turn_id="g1", on=False, text="")
    bus.publish("speech.speaking", agent_id="x", turn_id="g1", on=True, text="第二轮我再补一句。")
    assert first.property("reading") is False and second.property("reading") is True


def test_replay_button_reads_that_answer_again(tmp_path):
    """每条回复的“重读”：发 ui.replay（这家、这一问、全文）；朗读员先停掉正在念的，再念这一条。"""
    from PySide6.QtWidgets import QApplication
    from cuddlepuff import bus, chat, speech
    QApplication.instance() or QApplication([]); bus.reset()
    got = []
    bus.subscribe("ui.replay", lambda agent_id, turn_id, text: got.append((agent_id, turn_id, text)))
    w = chat.create(tmp_path, agents=lambda: [{"id": "x", "name": "X", "label": "X"}], default_target=lambda: "x")
    w.input.setPlainText("问"); w.send()
    bus.publish("brain.reply", text="再念一遍。", ok=True, login_cmd="", agent_id="x", turn_id="r1")
    msg = w.frames[("x", "r1")][-1]
    assert msg.rd.isEnabled()
    from PySide6.QtWidgets import QPushButton
    stray = [x for x in QApplication.topLevelWidgets() if isinstance(x, QPushButton) and x.isVisible()]
    assert stray == []           # 重读按钮不能自己变成一个小窗口（2026-12-12 用户：有个小窗口在拼命闪）
    msg.rd.click()
    assert got == [("x", "r1", "再念一遍。")]
    bus.reset()
    sp = speech.start(None, system_voice=False)
    heard = []
    sp.synth = lambda sentence, lang, voice: (heard.append(sentence), "skip")[1]
    bus.publish("ui.replay", agent_id="x", turn_id="r1", text="再念一遍。")
    _wait(lambda: heard)
    assert heard == ["再念一遍。"]


def test_quiet_ask_is_not_read_aloud(tmp_path):
    """speak=False 的那一问（ComfyUI 出错分析），回答不念；也不打断正在念的。"""
    from cuddlepuff import bus, speech
    bus.reset()
    sp = speech.start(None, system_voice=False)
    heard, stops = [], []
    sp.synth = lambda sentence, lang, voice: (heard.append(sentence), "skip")[1]
    old = sp.interrupt; sp.interrupt = lambda: (stops.append(1), old())[1]
    bus.publish("brain.ask", text="q", image="", targets=["x"], turn_id="explain-1", speak=False, mode="work", lead="")
    bus.publish("brain.reply", text="分析结果。", ok=True, login_cmd="", agent_id="x", turn_id="explain-1")
    _wait(lambda: heard, 1.0)
    assert heard == [] and stops == []
