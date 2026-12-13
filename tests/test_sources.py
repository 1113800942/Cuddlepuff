import numpy as np
from cuddlepuff.sources import voice


def test_models_listed():
    assert "small" in voice.MODELS


def test_short_silence_gives_empty_text_without_loading_model():
    got = []
    r = voice.Recorder(lambda: {"model": "small", "language": "auto", "model_dir": ""})
    r._stream = type("S", (), {"stop": lambda s: None, "close": lambda s: None})()
    r._chunks = [np.zeros((100, 1), "float32")]
    import threading
    ev = threading.Event()
    r.stop(lambda t: (got.append(t), ev.set()), lambda e: (got.append("ERR" + e), ev.set()))
    assert ev.wait(5) and got == [""]


def test_status_line_when_missing(tmp_path):
    s = voice.status({"model": "small", "language": "auto", "model_dir": str(tmp_path)})
    assert "没有加载" in s and "460" in s


def test_status_line_when_downloaded(tmp_path):
    p = tmp_path / "models--Systran--faster-whisper-small" / "snapshots" / "abc"
    p.mkdir(parents=True); (p / "model.bin").write_bytes(b"x")
    assert "没有加载" in voice.status({"model": "small", "language": "zh", "model_dir": str(tmp_path)})


def test_comfy_done_and_error_events():
    from cuddlepuff.sources import comfy
    got = []
    w = comfy.Watcher(lambda: {"comfy": {"url": "http://x"}}, lambda e, p: got.append((e, p)))
    w._log_tail = lambda c: "LOG"
    comfy._get = lambda base, path, timeout=4: {"a": {"status": {"messages": [["execution_error", {"node_type": "KSampler", "node_id": "3", "exception_message": "OOM", "traceback": ["tb"]}]]}}}
    c = {"url": "http://x"}
    w._tick(c, [], True)
    w._tick(c, [{"id": "a", "status": "in_progress", "execution_start_time": 0}], False)
    w._tick(c, [{"id": "a", "status": "failed"}], False)
    kinds = [e for e, _ in got]
    assert "avatar.progress" in kinds and "task.error" in kinds
    err = [p for e, p in got if e == "task.error"][0]
    assert "KSampler" in err["message"] and "OOM" in err["message"]




def test_snip_dir_and_hotkey_api(tmp_path, monkeypatch):
    from cuddlepuff.sources import snip
    monkeypatch.setenv("APPDATA", str(tmp_path))
    assert snip.shots_dir().exists()
    assert callable(snip.register_hotkey) and callable(snip.start)


def test_voice_timing_line():
    from cuddlepuff.sources import voice
    line = voice.timing_line("cuda", "small", 2.0, 0.0, 1.5, "zh", "auto")
    assert line.startswith("[voice] ") and "device=cuda" in line and "transcribe=1.5s" in line


def test_comfy_shows_running_time_not_estimate():
    """跑的时候只显示从开始到现在的运行时间，不给“估计”进度（用户 2026-12-11 定）。"""
    import time as _t
    from cuddlepuff.sources import comfy
    got = []
    w = comfy.Watcher(lambda: {"comfy": {}}, lambda e, p: got.append((e, p)))
    start = _t.time() * 1000 - 75_000                     # 75 秒前开始跑
    w._tick({}, [{"id": "a", "status": "in_progress", "execution_start_time": start}], False)
    ev, p = got[-1]
    assert ev == "avatar.progress" and p["value"] == -1.0 and "1:15" in p["label"]


def test_comfy_timer_runs_without_start_time():
    """用户报：跑的时候进度条在动，时间不走。ComfyUI 正在跑的任务有时不给开始时间：从第一次看到它在跑算起。"""
    import time as _t
    from cuddlepuff.sources import comfy
    got = []
    w = comfy.Watcher(lambda: {"comfy": {}}, lambda e, p: got.append(p["label"]))
    w._tick({}, [{"id": "b", "status": "in_progress"}], False)
    w._began["b"] -= 65_000                                   # 假装 65 秒前第一次看到
    w._tick({}, [{"id": "b", "status": "in_progress"}], False)
    assert "0:00" in got[0] and "1:05" in got[-1]


def test_hotkey_parse():
    from cuddlepuff.sources import hotkey
    assert hotkey.parse("Ctrl+Alt+V") == (0x2 | 0x1, ord("V"))
    assert hotkey.parse("Ctrl+Shift+F9") == (0x2 | 0x4, 0x78)
    assert hotkey.parse("Ctrl+Alt+Space") == (0x3, 0x20)
    assert hotkey.parse("Hyper+V") is None and hotkey.parse("") is None

