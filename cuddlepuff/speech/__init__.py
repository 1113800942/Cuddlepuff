"""speech 模块：把 AI 的回答念出来（本机 CPU，引擎 MOSS-TTS-Nano，见 engine_moss.py：自带声音和克隆的声音都用它，会念 19 种语言；它不会的语言用系统自带朗读）。
- 引擎只经一个接口调用：MossEngine.synth(text, lang, ref_wav=..., builtin=...)；排队、分句、播放都在这里，跟引擎无关
- 收 brain.delta：一句一句地念，写出第一句就开始念，不等整段写完；收 brain.reply：把剩下的念完（不是一段段来的接法，整段拆句念）
- 群聊：按回答出现的先后排队念，一家念完再念下一家；每家可以有自己的声音（voice_for(agent_id) 由组装处给）
- 收 brain.ask（用户又说话了）、brain.stop：不再往下念，排队的也清掉
- 收 ui.mute：静音 / 取消静音——只是桌宠自己不出声，不动系统音量；文字照常显示
不认识设置、对话窗口；模型文件夹、声音怎么挑都由组装处传进来。"""
import queue, re, threading
from pathlib import Path
from cuddlepuff import bus
from cuddlepuff.i18n import t
from cuddlepuff.speech.engine_moss import LANGS, MossEngine, is_installed as engine_installed

SENT_END = re.compile(r"(?<=[。！？!?；;…])|(?<=[.])\s|\n+")   # i18n-ok 字符范围，不是界面文字
CJK = re.compile(r"[一-鿿]")   # i18n-ok 字符范围，不是界面文字
KANA = re.compile(r"[぀-ヿ]"); HANGUL = re.compile(r"[가-힯]"); CYRILLIC = re.compile(r"[Ѐ-ӿ]")   # i18n-ok 字符范围，不是界面文字
# 声音代号："" ＝默认；"b:<名字>" ＝ MOSS 自带的声音；"clone:<文件夹>" ＝克隆的声音。
# 旧版的 "k:<号>"（Kokoro 声音，2026-12-12 去掉）读到时按默认声音念。
# 自带声音只放普通的中英文声音（不放 Trump、动漫角色名的日语声音、标“明星”的 Xiaoyu）。
# 菜单：(声音代号, 语言文件里的名字键)；第一个是默认（Lingyu，用户没另指定）。
CURATED = [("", "voice.b.Lingyu")] + [("b:" + n, "voice.b." + n) for n in
           ("Yuewen", "Ava", "Bella", "Junhao", "Zhiming", "Weiguo", "Adam", "Nathan")]   # 用户：全部放进菜单，让人自己选
DEFAULT_BUILTIN = "Lingyu"           # 默认声音（""）用的自带声音


def clean_for_speech(text):
    """念之前去掉不该念的：代码块、表格线、Markdown 符号、链接地址。"""
    text = re.sub(r"```.*?```", " ", text, flags=re.S)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", text)
    text = re.sub(r"https?://\S+", " ", text)
    text = re.sub(r"^\s*\|?[-:| ]+\|?\s*$", " ", text, flags=re.M)        # 表格分隔线
    text = text.replace("|", ", ")
    text = re.sub(r"[*_#>~]+", "", text)
    return re.sub(r"[ \t]+", " ", text).strip()


def list_clones(voices_dir):
    """克隆过的声音：voices_dir/<文件夹>/ref.wav + voice.json。返回 [(声音代号, 名字)]。"""
    import json
    out = []
    root = Path(voices_dir) if voices_dir else None
    if root is None or not root.is_dir():
        return out
    for f in sorted(root.iterdir()):
        if f.name == DRAFT:
            continue
        try:
            meta = json.loads((f / "voice.json").read_text(encoding="utf-8"))
            if (f / "ref.wav").is_file():
                out.append(("clone:" + str(f), meta.get("name") or f.name))
        except (OSError, ValueError):
            continue
    return out


PREVIEW = "__preview__"       # 试听用的假“一家”
DRAFT = "_draft"              # 克隆窗口试听时的临时声音（保存时改名，取消时删掉）
CLONE_SECONDS = 30            # 选录音时最多读前 30 秒，再从里面挑整句
CLONE_MAX = 12.0              # 参考录音最多留 12 秒（只留完整的句子）
CLONE_MIN = 3.0               # 少于 3 秒克隆不准
TARGET_RMS = 0.08             # 每句念之前统一到这个音量（约 -22 dBFS），峰值不超过 0.95
# 语速（用户 2026-12-12 验收后定）：克隆的声音不加快（保持录音里那个人自己的节奏，如 liora 的慵懒拖腔）；
# 自带声音按每句实际语速“按需加快”：比正常慢才加快，最多 SPEED 倍；本来就快的（如短英文句）不动。
SPEED = 1.15
NORMAL_RATE = {"cjk": 5.3, "kana_hangul": 7.0, "letter": 12.5}   # 正常语速：每秒几个汉字 / 假名韩文 / 字母


def load_audio(path, rate):
    """读任意录音文件（wav、mp3、m4a……，用 PyAV 解码）成单声道 float32，重采样到 rate。"""
    import av
    import numpy as np
    out = []
    with av.open(str(path)) as f:
        rs = av.AudioResampler(format="flt", layout="mono", rate=rate)
        for frame in f.decode(audio=0):
            for r in rs.resample(frame):
                out.append(r.to_ndarray().reshape(-1))
        for r in rs.resample(None):
            out.append(r.to_ndarray().reshape(-1))
    return np.concatenate(out).astype("float32") if out else np.zeros(0, "float32")


def save_clone(folder, name, samples, rate, text, extra=None):
    """把参考录音和文字存成一个克隆声音：folder/ref.wav + voice.json。
    extra＝(语言, 录音, 采样率, 文字)：同一个人另一种语言的录音，存成 ref_<语言>.wav（念那种语言时用它，音色不跑偏）。"""
    import json, wave
    import numpy as np
    folder = Path(folder); folder.mkdir(parents=True, exist_ok=True)
    pcm = (np.clip(np.asarray(samples, "float32"), -1, 1) * 32767).astype(np.int16)
    with wave.open(str(folder / "ref.wav"), "wb") as w:
        w.setnchannels(1); w.setsampwidth(2); w.setframerate(int(rate)); w.writeframes(pcm.tobytes())
    meta = {"name": name, "text": text, "lang": "zh" if CJK.search(text or "") else "en"}
    for f in folder.glob("ref_*.wav"):
        f.unlink()
    if extra is not None:
        lg, xs, xr, xt = extra
        pcm2 = (np.clip(np.asarray(xs, "float32"), -1, 1) * 32767).astype(np.int16)
        with wave.open(str(folder / f"ref_{lg}.wav"), "wb") as w:
            w.setnchannels(1); w.setsampwidth(2); w.setframerate(int(xr)); w.writeframes(pcm2.tobytes())
        meta["text_" + lg] = xt
    (folder / "voice.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    return folder


def pick_reference(segments, max_sec=CLONE_MAX, min_sec=CLONE_MIN):
    """从识别出的句子里挑参考录音：从头开始取完整的句子，总长不超过 max_sec。返回 (开始秒, 结束秒, 文字) 或 None。
    录音和文字必须一字一字对上，克隆的声音才稳（2026-12-11：硬截 15 秒、开头一句没识别到 → 念得忽快忽慢）。"""
    segs = [x for x in segments if x[1] > x[0] and x[2].strip()]
    if not segs:
        return None
    start = max(0.0, segs[0][0] - 0.1)
    keep = []
    for a, b, txt in segs:
        if keep and b - start > max_sec:
            break
        keep.append((a, b, txt))
    end = keep[-1][1] + 0.15
    if end - start < min_sec:
        return None
    sep = "" if any("\u4e00" <= ch <= "\u9fff" for ch in keep[0][2]) else " "   # i18n-ok 判断是不是汉字的范围，不是界面文字
    return start, end, sep.join(x[2] for x in keep)


def level(samples, target=TARGET_RMS, peak=0.95):
    """把一句话的音量调到统一标准：按响度缩放，再限制峰值（不同声音、不同句子之间不会忽大忽小）。"""
    import numpy as np
    x = np.asarray(samples, dtype="float32")
    if not len(x):
        return x
    rms = float(np.sqrt(np.mean(x * x)))
    if rms < 1e-4:
        return x
    x = x * (target / rms)
    m = float(np.max(np.abs(x)))
    return x * (peak / m) if m > peak else x


def speed_factor(sentence, samples, rate, most=SPEED):
    """这句该加快几倍：按字数算出正常语速下该念多久，跟实际念的（去掉前后静音）比；慢了才加快，最多 most 倍。"""
    import numpy as np
    x = np.abs(np.asarray(samples, dtype="float32"))
    if not len(x) or float(x.max()) < 1e-4:
        return 1.0
    on = np.nonzero(x > 0.02 * float(x.max()))[0]
    actual = (on[-1] - on[0]) / rate
    cjk = len(CJK.findall(sentence)); kh = len(KANA.findall(sentence)) + len(HANGUL.findall(sentence))
    letters = len(re.findall(r"[^\W\d_]", sentence)) - cjk - kh
    normal = cjk / NORMAL_RATE["cjk"] + kh / NORMAL_RATE["kana_hangul"] + max(0, letters) / NORMAL_RATE["letter"]
    if normal <= 0:
        return 1.0
    return float(min(most, max(1.0, actual / normal)))


def tempo(samples, rate, factor=SPEED):
    """变速不变调（WSOLA）：factor>1 念得更快。每一小段从原声里挑波形最接上的位置拼起来，所以音调、音色不变。"""
    import numpy as np
    x = np.asarray(samples, dtype="float32")
    if abs(factor - 1.0) < 1e-3 or len(x) < rate // 10:
        return x
    frame = int(0.04 * rate) // 2 * 2            # 40 毫秒一小段
    hop = frame // 2                             # 输出每次前进半段（50% 重叠）
    tol = int(0.012 * rate)                      # 前后最多挪 12 毫秒找最接得上的位置
    win = np.hanning(frame).astype("float32")
    n_out = int(len(x) / factor)
    out = np.zeros(n_out + frame, "float32"); norm = np.zeros(n_out + frame, "float32")
    xp = np.concatenate([x, np.zeros(frame + tol + hop, "float32")])
    step = 4                                     # 找位置时隔 4 个点比一次，够准也快
    pos = 0
    k = 0
    while k * hop < n_out:
        if k:
            nat = xp[pos + hop: pos + hop + frame: step]          # 上一段自然往下接的波形
            want = int(k * hop * factor)
            lo = max(0, want - tol); hi = min(len(x) - 1, want + tol)
            if hi > lo:
                seg = xp[lo: hi + frame: step]
                c = np.correlate(seg[: len(seg)], nat, mode="valid")
                pos = lo + int(np.argmax(c)) * step if len(c) else want
            else:
                pos = want
        o = k * hop
        out[o: o + frame] += xp[pos: pos + frame] * win
        norm[o: o + frame] += win
        k += 1
    norm[norm < 1e-3] = 1.0
    return (out / norm)[:n_out]


def log_line(text):
    """朗读记录：%APPDATA%\\Cuddlepuff\\logs\\speech.log（桌宠用 pythonw 跑，没有控制台，出问题全靠这个查）。"""
    import os, time
    print(text, flush=True)
    try:
        d = Path(os.environ.get("APPDATA", str(Path.home()))) / "Cuddlepuff" / "logs"
        d.mkdir(parents=True, exist_ok=True)
        f = d / "speech.log"
        if f.exists() and f.stat().st_size > 2_000_000:
            f.replace(d / "speech.old.log")
        with open(f, "a", encoding="utf-8") as fh:
            fh.write(time.strftime("%Y-%m-%d %H:%M:%S ") + text + "\n")
    except OSError:
        pass


_ZD = "零一二三四五六七八九"   # i18n-ok 数字的中文读法，不是界面文字


def _zh_int(n):
    """整数 → 中文读法（20 → 二十，105 → 一百零五，12000 → 一万二千）。"""
    if n == 0:
        return _ZD[0]
    out, units, big = "", ["", "十", "百", "千"], ["", "万", "亿"]   # i18n-ok
    groups = []
    while n:
        groups.append(n % 10000); n //= 10000
    for gi in range(len(groups) - 1, -1, -1):
        g = groups[gi]
        if g == 0:
            if out and not out.endswith(_ZD[0]): out += _ZD[0]
            continue
        part, zero = "", False
        for i in range(3, -1, -1):
            dgt = g // (10 ** i) % 10
            if dgt == 0:
                zero = bool(part)
            else:
                if zero: part += _ZD[0]; zero = False
                part += _ZD[dgt] + units[i]
        if out and g < 1000 and not out.endswith(_ZD[0]):
            out += _ZD[0]
        out += part + big[gi]
    if out.startswith("一十"):   # i18n-ok
        out = out[1:]
    return out


def zh_numbers(text):
    """中文句子里的阿拉伯数字改成中文读法（以前 ZipVoice 会用英文念数字；MOSS 的数字规范化工具在 Windows 装不了，照样先改好）。
    百分号 → 百分之…；带“年”的四位数逐字念（2027年 → 二零二七年）；小数 → …点…。"""
    def pct(m):
        return "百分之" + num(m.group(1))   # i18n-ok
    def num(t_):
        if "." in t_:
            a, b = t_.split(".", 1)
            return _zh_int(int(a)) + "点" + "".join(_ZD[int(c)] for c in b)   # i18n-ok
        return _zh_int(int(t_))
    text = re.sub(r"(\d+(?:\.\d+)?)\s*%", pct, text)
    text = re.sub(r"(\d{4})(?=\s*年)", lambda m: "".join(_ZD[int(c)] for c in m.group(1)), text)   # i18n-ok
    return re.sub(r"\d+(?:\.\d+)?", lambda m: num(m.group()), text)


def spell_acronyms(text):
    """GPT、AI 这种大写缩写，模型不认识会整个跳过：拆成一个个字母念（G P T）。"""
    return re.sub(r"(?<![A-Za-z])[A-Z]{2,}(?![A-Za-z])", lambda m: " ".join(m.group()), text)


def split_sentences(buf):
    """把攒着的文字切成“已经完整的几句”和“还没写完的尾巴”。"""
    parts = [p for p in SENT_END.split(buf)]
    if len(parts) <= 1:
        return [], buf
    done, tail = parts[:-1], parts[-1]
    return [p.strip() for p in done if p and p.strip()], tail


def lang_of(sentence, ui_lang="en"):
    """这句话是哪种语言：看文字（日、韩、俄、中）；拉丁字母的按界面语言（MOSS 会念的），否则当英文。"""
    if KANA.search(sentence):
        return "ja"
    if HANGUL.search(sentence):
        return "ko"
    if CYRILLIC.search(sentence):
        return "ru"
    if CJK.search(sentence):
        return "zh"
    return ui_lang if ui_lang in LANGS and ui_lang not in ("zh", "ja", "ko", "ru") else "en"


class Speaker:
    def __init__(self, models_dir, voice_for=None, muted=False, threads=4, ui_lang=None, system_say=None, post=None):
        self.model_dir = Path(models_dir) if models_dir else None   # 放各个语音模型的 models 文件夹
        self.voice_for = voice_for or (lambda agent_id: "")     # 这一家用哪个声音（空＝默认），由组装处给
        self.muted = muted
        self.threads = threads
        self.ui_lang = ui_lang or (lambda: "en")
        self.post = post or (lambda event, payload: bus.publish(event, **payload))   # 后台线程发事件：经组装处排回界面线程
        self.reading = None       # 正在念的那一段 (agent_id, turn_id)
        self.system_say = system_say          # system_say(text, lang)：念完才返回；没有就跳过这句
        self.engine = None        # MOSS 引擎（用到才加载；没装时 False）
        self.warned = set()       # 已经提示过“用不了”的克隆声音、旧的 Kokoro 声音代号
        self.preview_voice = ""
        self.bufs = {}            # (agent_id, turn_id) -> 还没念的尾巴
        self.fed = {}             # (agent_id, turn_id) -> 一段段收到的全部文字
        self.order = []           # 念的先后：(agent_id, turn_id)
        self.q = {}               # (agent_id, turn_id) -> [句子]
        self.done = set()         # 已经答完的
        # 群聊里大家接着聊的几轮用的是同一个 turn_id：同一家第二轮的回答必须当成新的一段排在后面，
        # 不能并进第一轮那段（2026-12-11：第二轮这家 [PASS] 发来空回答，把它第一轮还没念完的句子整段清掉了 → 听着像被下一家抢了）。
        self.cur = {}             # (agent_id, turn_id) -> 这家这一问“正在收”的那一段的内部编号 (agent_id, turn_id, 第几段)
        self.gen = 0              # 每次打断 +1：后台看到就不再念旧的
        self.cur_gen = 0; self.stream = None; self.rate = 24000
        self.wake = threading.Event()
        self.lock = threading.Lock()
        threading.Thread(target=self._loop, daemon=True).start()

    # ---- 引擎：只经 MossEngine.synth 这一个接口 ----
    def _engine(self):
        """MOSS 引擎；模型没装、加载失败都返回 None（调用的地方退一步交给系统朗读）。"""
        if self.engine is None:
            if engine_installed(self.model_dir):
                self.engine = MossEngine(self.model_dir, load_audio, threads=self.threads)
            else:
                print(f"[speech] MOSS model not installed under {self.model_dir}", flush=True)
                self.engine = False
        return self.engine or None

    @staticmethod
    def _clone_wav(folder, lang):
        """克隆声音用哪段参考录音：有这种语言专门的录音（ref_<语言>.wav）就用它；
        外语（不是中文）没有专门的录音时用英文录音（测试里外语跟英文录音最像），都没有就用 ref.wav。"""
        f = Path(folder)
        for name in (f"ref_{lang}.wav", "ref_en.wav" if lang != "zh" else "", "ref.wav"):
            if name and (f / name).is_file():
                return f / name
        return None

    def synth(self, sentence, lang, voice):
        """按语言和这一家的声音合成一句。返回 (samples, rate, 说明)、"skip"（这句不念）或 None（交给系统朗读）。
        voice：空＝默认；"b:<名字>"＝自带声音；"clone:<文件夹>"＝克隆的声音；旧的 "k:<号>" 按默认念。"""
        if lang not in LANGS:
            return None
        sentence = spell_acronyms(sentence)
        if lang == "zh":
            sentence = zh_numbers(sentence)
        voice = voice or ""
        eng = self._engine()
        if voice.startswith("clone:"):
            # 克隆的声音用不了时不悄悄换成默认声音（用户听到“中间突然换了个人”）：记下来、提示一次、这句跳过
            ref = self._clone_wav(voice[6:], lang)
            err = "model not installed" if eng is None else ("reference audio missing" if ref is None else "")
            if not err:
                try:
                    samples, rate = eng.synth(sentence, lang, ref_wav=ref)
                    if len(samples):
                        return samples, rate, f"clone {Path(voice[6:]).name} {ref.name}"
                    err = "empty audio"
                except Exception as e:
                    err = str(e)[:200]
            self._clone_problem(voice, err)
            return "skip"
        if voice.startswith("k:") and voice not in self.warned:
            self.warned.add(voice)
            log_line(f"[speech] old Kokoro voice {voice} -> default voice")
        name = voice[2:] if voice.startswith("b:") else DEFAULT_BUILTIN
        if eng is None:
            return None
        samples, rate = eng.synth(sentence, lang, builtin=name)
        k = speed_factor(sentence, samples, rate)          # 自带声音：慢了才加快（克隆的声音上面已返回，不加快）
        return tempo(samples, rate, k), rate, f"moss {name} x{k:.2f}"

    def _clone_problem(self, voice, err):
        log_line(f"[speech] clone voice failed ({Path(voice[6:]).name}): {err}")
        if voice not in self.warned:                 # 同一个声音只提示一次，不刷屏
            self.warned.add(voice)
            self.post("speech.problem", {"text": t("speech.clone_failed")})

    # ---- 收事件 ----
    def _mark(self, key, sentence=""):
        """告诉对话窗口现在念的是哪一段（换段时先把上一段的标记去掉）。带上这一段开头念的那句话：
        群聊几轮同一个 turn_id，同一家会有好几格，窗口按这句话找到真正在念的那一格（2026-12-12 用户：后面几个不亮）。"""
        if key == self.reading:
            return
        if self.reading is not None:
            self.post("speech.speaking", {"agent_id": self.reading[0], "turn_id": self.reading[1], "on": False, "text": ""})
        self.reading = key
        if key is not None:
            self.post("speech.speaking", {"agent_id": key[0], "turn_id": key[1], "on": True, "text": sentence})

    def preview(self, voice, text):
        """换声音时念一句试听：先停掉正在念的。"""
        self.interrupt()
        self.preview_voice = voice or ""
        self.finish(PREVIEW, "", text)

    def interrupt(self):
        self._mark(None)
        with self.lock:
            self.gen += 1
            self.bufs.clear(); self.fed.clear(); self.order.clear(); self.q.clear(); self.done.clear(); self.cur.clear()
        self._stop_audio()

    def _segment(self, agent_id, turn_id, new_ok=True):
        """这家这一问正在收的那一段；上一段已经答完（done）了就开新的一段（排到最后）。new_ok=False 时不开新段，返回 None。"""
        ext = (agent_id, turn_id)
        key = self.cur.get(ext)
        if key is None or key in self.done or key not in self.order:
            if not new_ok:
                return None
            n = (key[2] + 1) if key else 0
            key = (agent_id, turn_id, n)
            self.cur[ext] = key
        return key

    def feed(self, agent_id, turn_id, text):
        with self.lock:
            key = self._segment(agent_id, turn_id)
            if key not in self.q:
                self.q[key] = []; self.order.append(key)
            self.fed[key] = self.fed.get(key, "") + text
            buf = self.bufs.get(key, "") + text
            done, tail = split_sentences(buf)
            self.bufs[key] = tail
            self.q[key] += [s for s in (clean_for_speech(x) for x in done) if s]
        self.wake.set()

    def finish(self, agent_id, turn_id, full_text):
        with self.lock:
            streaming = self._segment(agent_id, turn_id, new_ok=False)   # 这一段是不是一段段收过来的（还没答完）
            if not full_text:                        # 群聊里没话要说：只丢掉“这一段”收到的半截，前面几段照念
                if streaming is not None:
                    self.q.pop(streaming, None); self.bufs.pop(streaming, None); self.fed.pop(streaming, None)
                    if streaming in self.order:
                        self.order.remove(streaming)
                    self.cur.pop((agent_id, turn_id), None)
                return
            if streaming is None:                    # 不是一段段来的接法：整段拆句，作为新的一段
                key = self._segment(agent_id, turn_id)
                self.q[key] = []; self.order.append(key)
                done, tail = split_sentences(full_text + "\n")
                self.q[key] += [s for s in (clean_for_speech(x) for x in done + [tail]) if s]
            else:
                key = streaming
                fed = self.fed.pop(key, "")
                tail = self.bufs.pop(key, "")
                if full_text.startswith(fed):        # 最后整段比一段段收到的多：多出来的也念
                    tail += full_text[len(fed):]
                done, last = split_sentences(tail + "\n")
                self.q[key] += [s for s in (clean_for_speech(x) for x in done + [last]) if s]
            self.done.add(key)
        self.wake.set()

    def _pending(self):
        with self.lock:
            return any(self.q.get(k) for k in self.order) or any(k not in self.done for k in self.order)

    # ---- 后台：一句一句念 ----
    def _next(self):
        with self.lock:
            while self.order:
                key = self.order[0]
                if self.q.get(key):
                    return key, self.q[key].pop(0), self.gen
                if key in self.done:                 # 这家念完了，轮到下一家
                    self.order.pop(0); self.q.pop(key, None); self.done.discard(key)
                    continue
                return None                          # 排在前面的还在写：等它
            return None

    PAUSE_SENTENCE = 0.25          # 句子之间停一下
    PAUSE_SPEAKER = 0.7            # 换一个 AI 说话停久一点

    def _loop(self):
        last_agent = None
        while True:
            item = self._next()
            if item is None:
                if self.reading is not None and not self._pending():
                    self._mark(None)                     # 全念完了：去掉标记
                self.wake.wait(0.3); self.wake.clear(); continue
            key, sentence, gen = item
            agent_id = key[0]
            if self.muted and agent_id != PREVIEW:      # 静音只管 AI 的回答；用户自己点的“试听”照样出声
                continue
            self._mark(key, sentence)
            lang = lang_of(sentence, self.ui_lang())
            self.cur_gen = gen
            self.cur_preview = agent_id == PREVIEW     # 播放时据此判断静音要不要停（试听不停）
            try:
                if last_agent is not None:
                    self._silence(self.PAUSE_SPEAKER if agent_id != last_agent else self.PAUSE_SENTENCE)
                last_agent = agent_id
                voice = self.preview_voice if agent_id == PREVIEW else self.voice_for(agent_id)
                out = self.synth(sentence, lang, voice)
                if out == "skip":
                    pass
                elif out is not None:
                    samples, rate, what = out
                    samples = level(samples)                 # 每句音量统一（语速在 synth 里按声音处理）
                    if gen == self.gen and (not self.muted or agent_id == PREVIEW):
                        log_line(f"[speech] {agent_id or '-'} {lang} {what} {len(samples) / rate:.1f}s {len(sentence)}ch")
                        self._play(samples, rate)
                elif self.system_say is not None:
                    log_line(f"[speech] {agent_id or '-'} {lang} system voice {len(sentence)}ch")
                    self.system_say(sentence, lang)
            except Exception as e:
                log_line(f"[speech] {e}")
                self._close_stream()

    # ---- 放声音：整个程序只有一条一直开着的声音通道，一句写完才写下一句，不会两句叠在一起 ----
    def _open_stream(self):
        if self.stream is None:
            import sounddevice as sd
            self.rate = int(sd.query_devices(kind="output")["default_samplerate"])   # 用声卡自己的采样率，免得声卡不认
            self.stream = sd.OutputStream(samplerate=self.rate, channels=1, dtype="float32")
            self.stream.start()
        return self.stream

    def _close_stream(self):
        st, self.stream = self.stream, None
        if st is not None:
            try:
                st.close()
            except Exception:
                pass

    def _play(self, samples, rate):
        import numpy as np
        st = self._open_stream()
        x = np.asarray(samples, dtype="float32")
        if rate != self.rate and len(x):                         # 换成声卡的采样率
            n = int(len(x) * self.rate / rate)
            x = np.interp(np.linspace(0, len(x) - 1, n), np.arange(len(x)), x).astype("float32")
        step = max(1, self.rate // 10)                           # 一次写 0.1 秒：打断时很快就停
        for i in range(0, len(x), step):
            if self.cur_gen != self.gen or (self.muted and not getattr(self, "cur_preview", False)):
                return
            st.write(x[i:i + step].reshape(-1, 1))

    def _silence(self, sec):
        self._play([0.0] * int(24000 * sec), 24000)

    def _stop_audio(self):
        pass                       # 不用 sd.stop()：那会连麦克风录音一起停；_play 看到打断自己会停


class _SystemVoice:
    """Windows 自带朗读（QTextToSpeech）。它只能在界面线程里用：后台线程经 Qt 信号交过去，等它念完再念下一句。"""
    def __init__(self):
        from PySide6.QtCore import QObject, Signal

        class Relay(QObject):
            say = Signal(str, str)
            stop = Signal()
        self.relay = Relay()                    # 在界面线程里建：信号排队到界面线程
        self.tts = None; self.idle = threading.Event(); self.idle.set(); self.started = False
        self.relay.say.connect(self._say); self.relay.stop.connect(self._stop)

    def _say(self, text, lang):
        try:
            from PySide6.QtTextToSpeech import QTextToSpeech
            if self.tts is None:
                self.tts = QTextToSpeech()
                self.tts.stateChanged.connect(self._state)
            loc = next((l for l in self.tts.availableLocales() if l.name().startswith(lang)), None)
            if loc is None:                     # 系统里没装这种语言的声音：这句不念
                self.idle.set(); return
            self.tts.setLocale(loc); self.tts.say(text)
        except Exception as e:
            print(f"[speech] system voice: {e}", flush=True); self.idle.set()

    def _state(self, st):
        from PySide6.QtTextToSpeech import QTextToSpeech
        if st == QTextToSpeech.State.Speaking:
            self.started = True
        elif st == QTextToSpeech.State.Error or (st == QTextToSpeech.State.Ready and self.started):
            self.idle.set()                     # 真的念过、念完了才放行下一句

    def _stop(self):
        if self.tts is not None:
            self.tts.stop()
        self.idle.set()

    def say_and_wait(self, text, lang):         # 后台线程调用
        self.started = False; self.idle.clear(); self.relay.say.emit(text, lang)
        self.idle.wait(120)

    def stop(self):
        self.relay.stop.emit()


def start(models_dir, voice_for=None, muted=False, ui_lang=None, system_voice=True, post=None):
    """组装处调用：开一个朗读员，接上事件。ui_lang() 给当前界面语言；system_voice=False 时不用系统朗读（测试用）。"""
    sysv = _SystemVoice() if system_voice else None
    sp = Speaker(models_dir, voice_for, muted, ui_lang=ui_lang,
                 system_say=sysv.say_and_wait if sysv else None, post=post)
    if sysv:
        old = sp._stop_audio
        sp._stop_audio = lambda: (old(), sysv.stop())
    quiet = set()                               # 不念的那几问（ComfyUI 出错分析，用户 2026-12-12：别突然出声吓人）
    def on_ask(text, image, speak=True, turn_id="", **_):
        if not speak:
            quiet.add(turn_id); return
        sp.interrupt()
    bus.subscribe("brain.ask", on_ask)
    bus.subscribe("brain.stop", lambda: sp.interrupt())
    bus.subscribe("brain.delta", lambda text, agent_id="", turn_id="", **_: None if turn_id in quiet else sp.feed(agent_id, turn_id, text))
    bus.subscribe("brain.reply", lambda text, ok, login_cmd, agent_id="", turn_id="", **_:
                  None if turn_id in quiet else sp.finish(agent_id, turn_id, text if ok else ""))
    def on_mute(on):                            # 只是桌宠不出声：系统音量不动，文字照常出
        sp.muted = on
        if on:
            sp.interrupt()
    bus.subscribe("ui.mute", on_mute)
    def on_preview(voice):
        from cuddlepuff import i18n
        from cuddlepuff.i18n import t
        text = t("voice.preview_text") if i18n.current() in ("zh", "en") else "Hello! This is how I sound."
        sp.preview(voice, text)
    bus.subscribe("speech.preview", on_preview)
    def on_replay(agent_id, turn_id, text):        # 对话窗口某条回复的“重读”：先停掉正在念的，再用这家的声音念这一条
        sp.interrupt()
        sp.finish(agent_id, turn_id or "replay", text)
    bus.subscribe("ui.replay", on_replay)
    return sp
