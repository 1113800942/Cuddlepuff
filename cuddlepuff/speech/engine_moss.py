"""MOSS-TTS-Nano 引擎（2026-12-12 起桌宠唯一的朗读引擎，替换 Kokoro + ZipVoice）。
对朗读员只露一个接口：MossEngine.synth(text, lang, ref_wav=参考录音 或 builtin=自带声音名) -> (单声道 float32, 采样率)。
- 克隆只靠参考录音（不用文字）；念法用官方默认（fixed 采样，用户 2026-12-12 试听后定）。
- 每段帧数有上限（按字数估时长 ×1.8 再加 1 秒），防止句尾多出一串乱话（测试时出现过）。
- 官方运行代码在 vendor/moss_tts_nano_onnx/（Apache-2.0，见那里的 NOTICE；由 _tools/vendor_moss.py 生成），这里不改它，只调用。"""
import math
import re
import threading
from pathlib import Path

VENDOR = Path(__file__).resolve().parents[2] / "vendor"

MODEL_DIR = "moss-tts-nano"          # models/ 下的文件夹：MOSS-TTS-Nano-100M-ONNX + MOSS-Audio-Tokenizer-Nano-ONNX
MANIFEST = "MOSS-TTS-Nano-100M-ONNX/browser_poc_manifest.json"
FPS = 12.5                           # 每秒 12.5 帧
CJK = re.compile(r"[一-鿿]")   # i18n-ok 字符范围，不是界面文字
KANA_HANGUL = re.compile(r"[぀-ヿ가-힯]")   # i18n-ok 字符范围，不是界面文字
LETTER = re.compile(r"[^\W\d_]")
# MOSS 会念的语言（官方表）；不在这里的交给系统朗读
LANGS = ("zh", "en", "de", "es", "fr", "ja", "it", "hu", "ko", "ru", "fa", "ar", "pl", "pt", "cs", "da", "sv", "el", "tr")


def frame_cap(text):
    """这段话最多生成几帧：按字数估时长（中文每秒 4 字、日韩每秒 6 字、字母每秒 11 个，都往慢里估）×1.8，再留 1 秒。"""
    cjk = len(CJK.findall(text)); kh = len(KANA_HANGUL.findall(text))
    other = len(LETTER.findall(text)) - cjk - kh
    est = cjk / 4.0 + kh / 6.0 + max(0, other) / 11.0
    return int(math.ceil(est * 1.8 * FPS)) + 12


def is_installed(models_dir):
    return models_dir is not None and (Path(models_dir) / MODEL_DIR / MANIFEST).is_file()


class MossEngine:
    def __init__(self, models_dir, load_audio, threads=4):
        """load_audio(path, rate) -> 单声道 float32（朗读员现成的读录音函数，读任意格式并重采样）。"""
        self.root = Path(models_dir) / MODEL_DIR if models_dir else None
        self.load_audio = load_audio
        self.threads = threads
        self.rt = None
        self.codes = {}               # 参考录音 → 编码（按文件修改时间失效）
        self.lock = threading.Lock()

    def _runtime(self):
        if self.rt is None:
            if self.root is None or not (self.root / MANIFEST).is_file():
                raise FileNotFoundError(self.root)
            import sys
            vendor = str(VENDOR)
            if vendor not in sys.path:
                sys.path.insert(0, vendor)
            from moss_tts_nano_onnx.onnx_tts_runtime import OnnxTtsRuntime
            rt = OnnxTtsRuntime(model_dir=str(self.root), thread_count=self.threads,
                                sample_mode="fixed", do_sample=True, execution_provider="cpu")
            rt.reference_loader = self._load_ref
            self.rt = rt
        return self.rt

    def _load_ref(self, path, rate, channels):
        import numpy as np
        x = np.asarray(self.load_audio(path, rate), dtype="float32")
        return np.repeat(x[None, :], channels, axis=0)[None].astype("float32")

    def _prompt(self, rt, ref_wav):
        p = Path(ref_wav)
        key = (str(p), p.stat().st_mtime)
        if key not in self.codes:
            self.codes = {k: v for k, v in self.codes.items() if k[0] != key[0]}
            self.codes[key] = rt.encode_reference_audio(p)
        return self.codes[key]

    def builtin_voices(self):
        """模型自带的声音名字（朗读员只放出其中挑过的几个）。"""
        with self.lock:
            return [v["voice"] for v in self._runtime().list_builtin_voices()]

    def synth(self, text, lang, ref_wav=None, builtin=None):
        """念 text：ref_wav＝克隆用的参考录音，或 builtin＝自带声音的名字（二选一）。
        返回 (单声道 float32 numpy, 采样率)；出错抛异常，由朗读员处理。lang 目前只用来记录，MOSS 自己认语言。"""
        import numpy as np
        with self.lock:
            rt = self._runtime()
            codes = (self._prompt(rt, ref_wav) if ref_wav is not None
                     else rt.resolve_prompt_audio_codes(voice=builtin, prompt_audio_path=None))
            gd = rt.manifest["generation_defaults"]
            gd["sample_mode"] = "fixed"; gd["do_sample"] = True
            prepared = str(rt.prepare_synthesis_text(text=text, voice="", enable_wetext=False,
                                                     enable_normalize_tts_text=True)["text"])
            rate = int(rt.codec_meta["codec_config"]["sample_rate"])
            parts = []
            chunks = rt.split_voice_clone_text(prepared, max_tokens=75) or [prepared]
            for i, chunk in enumerate(chunks):
                gd["max_new_frames"] = frame_cap(chunk)
                w = np.asarray(rt.synthesize_single_chunk(text=chunk, prompt_audio_codes=codes, streaming=False)["waveform"],
                               dtype="float32")
                parts.append(w.mean(axis=1) if w.ndim == 2 else w.reshape(-1))
                if i < len(chunks) - 1:
                    parts.append(np.zeros(int(rate * rt.estimate_voice_clone_inter_chunk_pause_seconds(chunk)), "float32"))
            return (np.concatenate(parts) if parts else np.zeros(0, "float32")), rate
