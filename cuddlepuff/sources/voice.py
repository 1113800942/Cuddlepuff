"""语音输入：点一下开始录音，再点一下停止，用本机 Whisper（faster-whisper，MIT）转成文字。
支持 99 种语言：language="auto" 时自动识别，也可以在设置里固定成某种语言（如 zh、en、ja）。
模型第一次用时自动下载到设置里的模型文件夹；录音只在本机处理，不上传。"""
import threading
from cuddlepuff.i18n import t

SAMPLE_RATE = 16000
MODELS = ["tiny", "base", "small", "medium", "large-v3"]   # 越大越准越慢；small 约 460 MB
_model = None
_model_key = None
_loading = False
_device = ""          # 实际用上的设备：cuda 或 cpu（计时记录用）
SIZES_MB = {"tiny": 75, "base": 145, "small": 460, "medium": 1500, "large-v3": 3000}


def is_downloaded(size, model_dir):
    from pathlib import Path
    if not model_dir:
        return False
    return any(Path(model_dir).glob(f"models--Systran--faster-whisper-{size}/snapshots/*/model.bin"))


def status(v):
    """给界面显示的一行状态。"""
    size, mdir = v.get("model", "small"), v.get("model_dir", "")
    lang = v.get("language", "auto")
    lang = t("voice.lang_auto") if lang in ("", "auto") else t("voice.lang_fixed", code=lang)
    if _model is not None and _model_key == (size, mdir):
        return t("voice.loaded", size=size, lang=lang)
    total = SIZES_MB.get(size, 0)
    if _loading:
        if not is_downloaded(size, mdir) and total:
            pct = min(99, int(_dir_mb(mdir, size) / total * 100))
            return t("voice.downloading", size=size, pct=pct, mb=total)
        return t("voice.loading", size=size)
    if is_downloaded(size, mdir):
        return t("voice.ready_soon", size=size)
    return t("voice.not_downloaded", size=size, mb=total)


def preload(v):
    """模型已经下载过的话，在后台提前加载好，说话时不用等。"""
    global _loading
    if _model is not None or not is_downloaded(v.get("model", "small"), v.get("model_dir", "")):
        return
    def work():
        try:
            _load_model(v.get("model", "small"), v.get("model_dir", ""))
        except Exception:
            pass
    threading.Thread(target=work, daemon=True).start()


def _dir_mb(model_dir, size):
    from pathlib import Path
    root = Path(model_dir) / f"models--Systran--faster-whisper-{size}"
    return sum(f.stat().st_size for f in root.rglob("*") if f.is_file()) / 1e6 if root.exists() else 0


def _load_model(size, model_dir):
    global _model, _model_key, _loading, _device
    if _model is None or _model_key != (size, model_dir):
      _loading = True
      try:
        from faster_whisper import WhisperModel
        try:
            _model = WhisperModel(size, device="cuda", compute_type="float16", download_root=model_dir or None)
            _device = "cuda"
        except Exception:      # 没有 N 卡或显卡不可用就用 CPU
            _model = WhisperModel(size, device="cpu", compute_type="int8", download_root=model_dir or None)
            _device = "cpu"
        _model_key = (size, model_dir)
      finally:
        _loading = False
    return _model


def transcribe(audio, size="small", language="auto", model_dir=""):
    """audio：16 kHz 单声道 float32 数组。返回识别出的文字。"""
    import time
    t0 = time.perf_counter()
    cold = _model is None or _model_key != (size, model_dir)
    model = _load_model(size, model_dir)
    t1 = time.perf_counter()
    lang = None if language in ("", "auto") else language
    prompt = None
    from cuddlepuff import i18n
    if lang == "zh" or (lang is None and i18n.current() == "zh"):
        prompt = "以下是普通话的句子，用简体中文。"   # i18n-ok 给识别模型的提示，不是界面文字：不加的话中文常被写成繁体
    segs, info = model.transcribe(audio, language=lang, vad_filter=True, beam_size=5, initial_prompt=prompt)
    text = "".join(s.text for s in segs).strip()     # 结果是边迭代边算的，算完才计时
    t2 = time.perf_counter()
    print(timing_line(_device, size, len(audio) / SAMPLE_RATE, t1 - t0 if cold else 0.0, t2 - t1,
                      getattr(info, "language", "?"), language), flush=True)
    return text


def transcribe_segments(audio, size="small", language="auto", model_dir=""):
    """克隆声音用：返回 (语言, [(开始秒, 结束秒, 文字), ...])。不用静音过滤、不加中文提示（之前开着它们，英文录音开头一整句被漏掉）；
    先自动认语言，是中文再带“简体”提示重听一遍（不然常写成繁体）。"""
    model = _load_model(size, model_dir)
    lang = None if language in ("", "auto") else language
    segs, info = model.transcribe(audio, language=lang, vad_filter=False, beam_size=5)
    out = [(float(x.start), float(x.end), x.text.strip()) for x in segs]
    got = getattr(info, "language", "") or ""
    if got == "zh":
        segs, info = model.transcribe(audio, language="zh", vad_filter=False, beam_size=5,
                                      initial_prompt="以下是普通话的句子，用简体中文。")   # i18n-ok 给识别模型的提示，不是界面文字
        out = [(float(x.start), float(x.end), x.text.strip()) for x in segs]
    return got, [x for x in out if x[2]]


def timing_line(device, size, audio_s, load_s, run_s, lang, setting):
    """语音识别计时记录（写进日志，用来查忽快忽慢）。"""
    import time
    return (f"[voice] {time.strftime('%Y-%m-%d %H:%M:%S')} device={device or '?'} model={size} "
            f"audio={audio_s:.1f}s load={load_s:.1f}s transcribe={run_s:.1f}s lang={lang} setting={setting}")


class Recorder:
    """start() 开始录；stop(on_text, on_error) 停止并在后台线程里转文字，结果用回调交回。"""
    def __init__(self, get_voice_settings):
        self._get = get_voice_settings
        self._chunks = []
        self._stream = None

    def status(self):
        return status(self._get())

    def preload(self):
        preload(self._get())

    def loaded(self):
        """模型已经加载好（界面据此停止刷新状态行）。"""
        v = self._get()
        return _model is not None and _model_key == (v.get("model", "small"), v.get("model_dir", ""))

    @property
    def recording(self):
        return self._stream is not None

    def start(self):
        import sounddevice as sd
        self._chunks = []
        self._stream = sd.InputStream(samplerate=SAMPLE_RATE, channels=1, dtype="float32",
                                      callback=lambda data, *_: self._chunks.append(data.copy()))
        self._stream.start()

    def transcribe_audio(self, audio):
        """一段 16 kHz 单声道声音转文字（在调用的线程里做；克隆声音时听录音里说的字用）。"""
        v = self._get()
        return transcribe(audio, v.get("model", "small"), v.get("language", "auto"), v.get("model_dir", ""))

    def transcribe_segments(self, audio):
        """克隆声音时用：录音里每一句话的起止时间和文字（见上面的 transcribe_segments）。"""
        v = self._get()
        return transcribe_segments(audio, v.get("model", "small"), v.get("language", "auto"), v.get("model_dir", ""))

    def stop(self, on_text, on_error):
        import numpy as np
        st, self._stream = self._stream, None
        if st is None:
            return
        st.stop(); st.close()
        audio = np.concatenate(self._chunks)[:, 0] if self._chunks else np.zeros(0, "float32")
        v = self._get()

        def work():
            try:
                on_text(transcribe(audio, v.get("model", "small"), v.get("language", "auto"), v.get("model_dir", "")) if len(audio) > SAMPLE_RATE // 4 else "")
            except Exception as e:
                on_error(str(e))
        threading.Thread(target=work, daemon=True).start()
