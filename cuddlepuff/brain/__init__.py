"""brain 模块：统一入口“问一句，拿回答”。收 brain.ask，回 brain.reply。
三种插头：openai（本地模型或 API，兼容 OpenAI 格式）、cli（本机命令行工具，用用户自己的登录）、
acp（命令行工具 / 官方连接小程序的 ACP 模式：边生成边交回、能看到在用的工具、要紧操作先问用户，见 acp_link.py）。

“座位”：对话窗口里每个勾上的 AI 一个座位（各自的会话）。brain.ask 带 targets（要问谁，档案 id 列表；空＝当前默认那家）。
群聊（targets 不止一个）：大家同时答，谁先答完谁先交回；用户不说话时，把别人的新发言交给各家接着说，最多 3 轮；
用户一发言（或点停止）就全部停下。每个座位记得自己看到哪条为止，新进来的（或回到旧对话）补最近约 20 条文字。
收 brain.stop 停掉；收 ui.permission_answer 交给对应的 ACP；收 chat.switched 换了一段对话（重置座位、换上旧对话的记录）；
收 agent.switched 关掉所有座位。
交回的事件都带 agent_id（档案 id）和 turn_id（这一问的编号），对话窗口据此把字放进对应那条。
不用 Qt；在后台线程里调用，结果经 post 交回（由组装处保证回到界面线程）。"""
import base64, inspect, json, mimetypes, os, shlex, subprocess, threading, time, urllib.error, urllib.request
from cuddlepuff import bus
from cuddlepuff.i18n import t

MAX_AUTO_ROUNDS = 3        # 群聊里用户不说话时，AI 们自己最多接几轮
CATCHUP = 20               # 补给一个座位的最近几条
EXCERPT = 120              # 更早的只留开头几个字


def build_cli_args(cmd, prompt, cont_args="", continuing=False, cont_command=""):
    """把用户填的命令拆成参数列表，{prompt} 换成问题；不经过 shell。
    续接：有“续接命令”就整条换成它（如 Codex 的 codex exec resume --last），否则在后面追加续接参数。"""
    if continuing and cont_command:
        cmd, cont_args = cont_command, ""
    args = _fix_exe(_split(cmd))
    if not any("{prompt}" in a for a in args):
        args.append("{prompt}")
    args = [a.replace("{prompt}", prompt) for a in args]
    if continuing and cont_args:
        args += _split(cont_args)
    return args


def _fix_exe(args):
    """程序路径里有空格却没加引号（如 C:\\Program Files\\…\\codex.exe），或只有半边引号：
    把前面几段拼回去，拼出一个真实存在的文件就用它。"""
    import shutil
    from pathlib import Path
    if not args:
        return args
    first = args[0].strip('"')
    if Path(first).is_file() or shutil.which(first):
        return [first] + args[1:]
    for i in range(1, len(args)):
        cand = " ".join(args[: i + 1]).strip('"')
        if Path(cand).is_file():
            return [cand] + args[i + 1:]
    return [first] + args[1:]


def _split(cmd):
    """拆命令。Windows 路径里的反斜杠要原样保留（posix 拆法会把它吃掉）。"""
    if os.name == "nt" or "\\" in cmd:
        return [a[1:-1] if len(a) > 1 and a[0] == a[-1] and a[0] in "\"'" else a for a in shlex.split(cmd, posix=False)]
    return shlex.split(cmd, posix=True)


class Seat:
    """一个座位：一个 AI 的会话状态。"""
    def __init__(self, agent_id):
        self.agent_id = agent_id
        self.history = []          # openai：多轮对话
        self.cli_started = False   # cli：第一次之后才追加续接参数
        self.link = None; self.link_key = None   # acp：一直开着的子进程
        self.proc = None           # cli：正在跑的子进程（停止时杀掉）
        self.seen = 0              # 对话记录里，这个座位已经看到第几条为止
        self.stopped = False
        self.busy = False
        self.turn_id = ""

    def close(self):
        if self.link is not None:
            self.link.close()
        self.link = None; self.link_key = None

    def stop(self):
        self.stopped = True
        if self.link is not None:
            self.link.cancel()
        p = self.proc
        if p is not None and p.poll() is None:
            p.kill()


_seats = {}                 # agent_id -> Seat
_log = []                   # 这段对话的记录：[{who, agent_id, text}]，who = "user" 或 AI 的名字
_state = {"epoch": 0}       # 用户每发一句 / 点停止 +1：旧的群聊轮次看到就不再接着跑
_lock = threading.Lock()


def seat(agent_id):
    with _lock:
        if agent_id not in _seats:
            _seats[agent_id] = Seat(agent_id)
        return _seats[agent_id]


def close_acp():
    """关掉所有座位的 ACP 子进程（测试、换接法时用）。"""
    for s in list(_seats.values()):
        s.close()


def ask_cli(b, text, image, st=None):
    st = st or seat("")
    if image:      # 复制到工作目录下，命令行工具读自己目录里的文件不用额外授权
        import shutil
        from pathlib import Path
        inbox = Path.cwd() / "_inbox"; inbox.mkdir(exist_ok=True)
        dst = inbox / f"{int(time.time())}_{Path(image).name}"
        shutil.copy(image, dst); image = str(dst)
    prompt = text if not image else text + "\n\n" + t("brain.read_image", path=image)
    args = build_cli_args(b["cli_command"], prompt, b.get("cli_continue", ""),
                          continuing=b.get("continue_session") and st.cli_started,
                          cont_command=b.get("cli_continue_command", ""))
    try:
        r = _run(args, st, cwd=b.get("workdir") or None)
    except FileNotFoundError:
        raise RuntimeError(t("brain.cmd_not_found", cmd=args[0])) from None
    if r.returncode != 0:
        err = (r.stderr or r.stdout or t("brain.cmd_exit", code=r.returncode)).strip()[-800:]
        if needs_login(err):
            raise NeedLogin(args[0], err)
        raise RuntimeError(err)
    st.cli_started = True
    return r.stdout.strip()


def _run(args, st=None, cwd=None):
    # 桌宠用 pythonw 启动（没有黑窗口），这时再启动命令行程序 Windows 会给它新开一个黑窗口：明确叫它别开
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True,
                            encoding="utf-8", errors="replace", creationflags=flags, cwd=cwd)   # 在 AI 的工作文件夹里跑
    if st is not None:
        st.proc = proc                     # 用户点“停止”时杀掉它
    try:
        out, err = proc.communicate(timeout=900)
    except subprocess.TimeoutExpired:
        proc.kill(); out, err = proc.communicate()
    finally:
        if st is not None:
            st.proc = None
    return subprocess.CompletedProcess(args, proc.returncode, out, err)


def get_acp(b, post, st=None):
    """拿到（必要时新开）这个座位的 ACP 子进程。接法（命令、环境变量）变了就关掉旧的重开。"""
    from cuddlepuff.brain.acp_link import AcpLink
    from pathlib import Path
    st = st or seat("")
    args = _fix_exe(_split(b["acp_command"]))
    key = (tuple(args), tuple(sorted((b.get("acp_env") or {}).items())))
    if st.link is None or st.link_key != key:
        st.close()
        aid = st.agent_id
        def tagged(event, payload, _aid=aid):          # 交回的事件带上是哪个座位
            payload = dict(payload); payload.setdefault("agent_id", _aid); payload.setdefault("turn_id", st.turn_id)
            post(event, payload)
        st.link = AcpLink(args, tagged, env=b.get("acp_env") or {}, cwd=b.get("workdir") or str(Path.home()),
                          log_path=str(Path.cwd() / "_logs" / "acp-agent.log"))
        st.link_key = key
    st.link.prefs.update(b.get("acp_options") or {})     # 用户在右键菜单选过的模型：开会话后设回去
    return st.link


def build_openai_body(b, text, image, history):
    content = text
    if image:
        mime = mimetypes.guess_type(image)[0] or "image/png"
        data = base64.b64encode(open(image, "rb").read()).decode()
        content = [{"type": "text", "text": text}, {"type": "image_url", "image_url": {"url": f"data:{mime};base64,{data}"}}]
    msgs = [{"role": "system", "content": b.get("system_prompt") or t("brain.system_prompt")}]
    if b.get("continue_session"):
        msgs += history
    msgs.append({"role": "user", "content": content})
    return {"model": b["model"], "messages": msgs}, {"role": "user", "content": text}


# “模型”留空时自动选（用户 2026-12-12 定：留空就用这一家推荐的默认模型；以前发 "default"，官方接口不认）：
# 先用档案给的这一家推荐模型（settings 按 PROVIDERS 里的 model 给 default_model），没有就问这家要模型清单，
# 按它给的顺序挑第一个能聊天的（跳过向量、语音、画图等），记住，同一个地址不再重复问。
_auto_models = {}
_NOT_CHAT = ("embed", "tts", "whisper", "audio", "image", "imagine", "moderation", "transcribe", "realtime",
             "dall-e", "rerank", "guard", "speech", "voice", "video", "ocr", "babbage", "davinci")


def pick_chat_model(ids):
    """从模型清单（按那家给的顺序）里挑第一个能聊天的；一个都没有返回空。"""
    for i in ids:
        if not any(k in i.lower() for k in _NOT_CHAT):
            return i
    return ""


def resolve_model(b):
    if b.get("model"):
        return b["model"]
    if b.get("default_model"):
        return b["default_model"]
    key = (b.get("base_url", ""), b.get("api_key", "")[:8])
    if key not in _auto_models:
        _auto_models[key] = pick_chat_model([m[0] for m in list_api_models(b, keep_order=True)])
    if not _auto_models[key]:
        _auto_models.pop(key)                 # 下次再试（可能刚才没联网）
        raise RuntimeError(t("brain.no_model"))
    return _auto_models[key]


def chat_url(base):
    """用户只填了 http://127.0.0.1:8081 这种也行：没有 /v1 就自动补上。"""
    base = base.strip().rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    if not base.rsplit("/", 1)[-1].startswith("v"):
        base += "/v1"
    return base + "/chat/completions"


def ask_openai(b, text, image, st=None):
    history = st.history if st is not None else []
    b = dict(b, model=resolve_model(b))
    body, user_msg = build_openai_body(b, text, image, history)
    url = chat_url(b["base_url"])
    headers = {"Content-Type": "application/json"}
    if b.get("api_key"):
        headers["Authorization"] = "Bearer " + b["api_key"]
    if b.get("project"):                      # 少数几家（如 Yandex）要带项目 / 目录 ID
        headers["OpenAI-Project"] = b["project"]
    req = urllib.request.Request(url, data=json.dumps(body).encode(), headers=headers)
    # 请求放到后台线程里等：用户点“停止”时这里马上返回，不再干等对方回完（2026-12-12 用户：Gemini 思考中点停止没反应）。
    # 停下后对方晚到的回答直接丢掉，也不记进多轮记录。
    box = {}
    def fetch():
        try:
            with urllib.request.urlopen(req, timeout=300) as r:
                box["reply"] = json.loads(r.read())["choices"][0]["message"]["content"]
        except urllib.error.HTTPError as e:   # 把服务商返回的原因一起显示出来（如“找不到模型”“密钥不对”）
            box["err"] = RuntimeError(f"HTTP {e.code}: " + e.read().decode("utf-8", "replace")[:500])
        except Exception as e:
            box["err"] = e
    th = threading.Thread(target=fetch, daemon=True); th.start()
    while th.is_alive():
        th.join(0.1)
        if st is not None and st.stopped:
            return ""
    if "err" in box:
        raise box["err"]
    reply = box["reply"]
    history.extend([user_msg, {"role": "assistant", "content": reply}])
    del history[:-20]
    return reply.strip()


def list_api_models(b, limit=80, keep_order=False):
    """API 接法：向那家要它的模型清单（OpenAI 兼容的 /models；Anthropic 也认）。要不到返回 []。"""
    base = chat_url(b["base_url"])[: -len("/chat/completions")]
    headers = {}
    if b.get("api_key"):
        headers = {"Authorization": "Bearer " + b["api_key"], "x-api-key": b["api_key"], "anthropic-version": "2023-06-01"}
    if b.get("project"):
        headers["OpenAI-Project"] = b["project"]
    try:
        with urllib.request.urlopen(urllib.request.Request(base + "/models", headers=headers), timeout=15) as r:
            data = json.loads(r.read())
    except Exception as e:
        print(f"[brain] model list failed: {e}", flush=True)
        return []
    items = data.get("data") if isinstance(data, dict) else data
    ids = []
    for m in items or []:
        mid = m.get("id") if isinstance(m, dict) else str(m)
        if mid and mid not in ids:
            ids.append(mid)
    return [[i, i] for i in (ids if keep_order else sorted(ids))[:limit]]   # keep_order：按那家给的顺序（通常新的在前）


LOGIN_HINTS = ("not logged in", "not signed in", "please run /login", "grok login", "login required", "unauthorized")


def needs_login(err):
    e = err.lower()
    return any(h in e for h in LOGIN_HINTS)


class NeedLogin(Exception):
    def __init__(self, exe, detail):
        super().__init__(detail); self.exe = exe


def catchup_text(entries, me_label, others):
    """给一个座位补上它还没看到的对话（文字）：最近 CATCHUP 条全文，更早的只留开头几个字。
    群聊（others 不空）时，就算没有要补的，也要先告诉它“你是谁、在和谁群聊”。"""
    head = t("brain.group_intro", me=me_label, others=", ".join(others)) if others else ""
    if not entries:
        return head
    old, recent = entries[:-CATCHUP], entries[-CATCHUP:]
    lines = []
    if old:
        lines.append(t("brain.catchup_older"))
        lines += [f"[{_name(e)}] {e['text'][:EXCERPT]}" + ("…" if len(e["text"]) > EXCERPT else "") for e in old]
        lines.append("")
    lines += [f"[{_name(e)}] {e['text']}" for e in recent]
    return (head + "\n" if head else "") + t("brain.catchup", lines="\n".join(lines))


def _name(e):
    return t("brain.user_name") if e["who"] == "user" else e["who"]


def ask_one(b, st, text, image, post):
    """一个座位答一句（在后台线程里跑）。返回 (回答, ok, login_cmd)。"""
    try:
        if b["mode"] == "acp":
            try:
                ans = get_acp(b, post, st).ask(text, image, new_session=not b.get("continue_session", True))
            except FileNotFoundError:
                raise RuntimeError(t("brain.cmd_not_found", cmd=_split(b["acp_command"])[0])) from None
            except Exception as e:
                st.close()             # 子进程出了问题：下次重开
                if needs_login(str(e)):
                    raise NeedLogin(_fix_exe(_split(b["acp_command"]))[0], str(e)) from None
                raise
        elif b["mode"] == "cli":
            ans = ask_cli(b, text, image, st)
        else:
            ans = ask_openai(b, text, image, st)
        if st.stopped:
            ans = (ans + "\n\n" if ans else "") + t("brain.stopped")
        return ans or t("brain.no_answer"), True, ""
    except NeedLogin as e:
        return t("brain.need_login"), False, e.exe
    except Exception as e:     # 出错说明里不带密钥
        if st.stopped:
            return t("brain.stopped"), True, ""
        return t("brain.error", err=e), False, ""


def start(get_settings, post):
    """get_settings(agent_id) 返回 {"brain": 那一家的接法}（agent_id 为空＝当前默认那家）；
    post(event, payload) 把结果交回界面线程。"""
    takes_id = len(inspect.signature(get_settings).parameters) > 0

    def conf(aid):
        return (get_settings(aid) if takes_id else get_settings())["brain"]

    def run_round(targets, text, image, turn_id, epoch, round_no, group):
        """一轮：targets 里每家同时答；全部答完、还是同一 epoch、是群聊 → 接着下一轮。"""
        left = {"n": len(targets)}; spoke = []
        def one(aid):
            st = seat(aid); st.stopped = False; st.turn_id = turn_id; st.busy = True
            try:
                b = conf(aid)
                label = b.get("label", "")
                others = [conf(o).get("label", o) for o in targets if o != aid] if group else []
                unseen = [e for e in _log[st.seen:] if not (e["who"] != "user" and e.get("agent_id") == aid)]   # 自己说的不用补
                if round_no == 0:
                    unseen = unseen[:-1] if unseen and unseen[-1]["who"] == "user" else unseen   # 用户这句单独放
                    prompt = (catchup_text(unseen, label, others) + "\n\n" if (unseen or others) else "") + text
                else:
                    if not unseen:
                        return
                    prompt = catchup_text(unseen, label, others) + "\n\n" + t("brain.group_continue")
                st.seen = len(_log)
                post("brain.agent", {"label": label, "agent_id": aid, "turn_id": turn_id})
                ans, ok, login = ask_one(b, st, prompt, image if round_no == 0 else "", post)
                passed = group and round_no > 0 and ans.strip().upper().startswith("[PASS]")
                post("brain.reply", {"text": "" if passed else ans, "ok": ok, "login_cmd": login,
                                     "agent_id": aid, "turn_id": turn_id})
                if ok and not passed and not st.stopped:
                    with _lock:
                        _log.append({"who": label, "agent_id": aid, "text": ans})
                        st.seen = len(_log)
                    spoke.append(aid)
            finally:
                st.busy = False
                with _lock:
                    left["n"] -= 1; last = left["n"] == 0
                if last and group and spoke and _state["epoch"] == epoch and round_no < MAX_AUTO_ROUNDS:
                    run_round(targets, "", "", turn_id, epoch, round_no + 1, group)   # 没人插话：大家接着聊
        for aid in targets:
            threading.Thread(target=one, args=(aid,), daemon=True).start()

    def on_ask(text, image="", targets=None, turn_id="", speak=True):   # speak 是给朗读员的，大脑不管
        targets = [a for a in (targets or [""])] or [""]
        for s in _seats.values():                 # 用户一发言：正在说的全部停下
            if s.busy:
                s.stop()
        _state["epoch"] += 1
        with _lock:
            _log.append({"who": "user", "agent_id": "", "text": text})
        run_round(targets, text, image, turn_id or str(_state["epoch"]), _state["epoch"], 0, len(targets) > 1)
    bus.subscribe("brain.ask", on_ask)

    def on_stop():                   # 用户点了“停止”：所有座位都停
        _state["epoch"] += 1
        for s in list(_seats.values()):
            s.stop()
    bus.subscribe("brain.stop", on_stop)

    def on_permission_answer(request_id, option_id):
        for s in list(_seats.values()):
            if s.link is not None:
                s.link.answer_permission(request_id, option_id)
    bus.subscribe("ui.permission_answer", on_permission_answer)

    def on_chat_switched(history):   # 对话窗口换了一段对话（新对话 / 回到旧的）：座位重开，记录换成那段对话
        _state["epoch"] += 1
        with _lock:
            _log.clear()
            for m in history:
                _log.append({"who": "user" if m["role"] == "user" else (m.get("agent") or "AI"),
                             "agent_id": m.get("agent_id", ""), "text": m["text"]})
            for s in _seats.values():
                s.stop(); s.stopped = False
                s.history.clear(); s.cli_started = False; s.seen = 0
                if s.link is not None:
                    s.link.session_id = None       # 子进程留着，下一问开新会话
    bus.subscribe("chat.switched", on_chat_switched)

    def on_switched(profile_id):     # 设置里换了接法：所有座位关掉重开
        for s in list(_seats.values()):
            s.stop(); s.close(); s.history.clear(); s.cli_started = False
    bus.subscribe("agent.switched", on_switched)

    def models_of(aid):
        """这一家能在右键菜单里换的：ACP 接法问它自己，API 接法问服务商要清单，普通命令行不做（用户定：复杂的不管）。"""
        b = conf(aid)
        if b.get("mode") == "acp":
            return get_acp(b, post, seat(aid)).list_options()
        if b.get("mode") == "openai":
            choices = list_api_models(b)
            cur = b.get("model", "")
            if cur and not any(c[0] == cur for c in choices):
                choices.insert(0, [cur, cur])
            return [{"id": "model", "name": "Model", "category": "model", "current": cur, "choices": choices}] if choices else []
        return []

    def on_list_models(agent_id):
        def work():
            try:
                opts = models_of(agent_id)
            except Exception as e:
                print(f"[brain] list models {agent_id}: {e}", flush=True); opts = []
            post("brain.models", {"agent_id": agent_id, "options": opts})
        threading.Thread(target=work, daemon=True).start()
    bus.subscribe("ui.list_models", on_list_models)

    def on_set_model(agent_id, config_id, value):
        """ACP 接法当场换（API 接法由设置存到档案，下一句就用新模型）。"""
        def work():
            st = seat(agent_id)
            if conf(agent_id).get("mode") == "acp" and st.link is not None:
                try:
                    opts = st.link.set_option(config_id, value)
                    post("brain.models", {"agent_id": agent_id, "options": opts})
                except Exception as e:
                    print(f"[brain] set model: {e}", flush=True)
        threading.Thread(target=work, daemon=True).start()
    bus.subscribe("ui.set_model", on_set_model)
