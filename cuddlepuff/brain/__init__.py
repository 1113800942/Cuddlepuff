"""brain 模块：统一入口“问一句，拿回答”。收 brain.ask，回 brain.reply。
三种插头：openai（本地模型或 API，兼容 OpenAI 格式）、cli（本机命令行工具，用用户自己的登录）、
acp（命令行工具 / 官方连接小程序的 ACP 模式：边生成边交回、能看到在用的工具、要紧操作先问用户，见 acp_link.py）。

“座位”：对话窗口里每个勾上的 AI 一个座位（各自的会话）。brain.ask 带 targets（要问谁，档案 id 列表；空＝当前默认那家）。
群聊（targets 不止一个）：brain.ask 的 mode 是 discuss（讨论）或 work（执行），由对话窗口按用户说的话切换；
怎么发、发给谁、带什么上下文见 teamwork.py（2026-12-15 用户定：不重复、只说分歧、上下文不越背越长）。
用户一发言（或点停止）就全部停下。每个座位记得自己看到哪条为止，新进来的（或回到旧对话）补最近约 20 条文字。
收 brain.stop 停掉；收 ui.permission_answer 交给对应的 ACP；收 chat.switched 换了一段对话（重置座位、换上旧对话的记录）；
收 agent.switched 关掉所有座位。
交回的事件都带 agent_id（档案 id）和 turn_id（这一问的编号），对话窗口据此把字放进对应那条。
不用 Qt；在后台线程里调用，结果经 post 交回（由组装处保证回到界面线程）。"""
import base64, inspect, json, mimetypes, os, shlex, subprocess, threading, time, urllib.error, urllib.request
from cuddlepuff import bus
from cuddlepuff.brain import handoff, skills, teamwork, cli_live, group_rules
from cuddlepuff.i18n import t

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
        self.gate = threading.Lock()   # 同一家一次只答一问：被打断的那一问收完尾，下一问才开始
        self.runs = 0              # 第几次答（打断时认准是哪一次）
        self.on_text = lambda s: None      # 它中途说的话往哪送（turn 里设）
        self.live = None           # 正在跑的、能中途收话的命令行（cli_live.LiveCli）；不支持的是 None
        self.want = ""             # 用户最新一问的编号：同一家还没开始的旧一问就不用做了，话并到新的里
        self.told = 0              # unanswered 里前几句已经中途送进去了
        self.unanswered = []       # 用户对这一家说过、还没答完的话
        self.cut = ""              # 上一件事怎么断的："new"＝被新的话切断，"stop"＝用户按了停止
        self.recap = False         # 这一家的会话断了、要重开：这一问把前面的对话重新补给它（2026-12-15）
        self.skills_sent = set()   # 技能库：这段对话里已经交给它的勾选技能
        self.tools = []            # 交接卡：这一问里它做了什么（ACP 报上来的“读 / 写哪个文件、跑什么命令”）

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


def forgets(b, st):
    """这一问会不会开一段什么都不记得的新会话（2026-12-15：第一句被打断，重开的 Claude 丢了技能和要求）。
    返回 ""＝接着上次的会话；"lost"＝本来能接、但断了（第一句没跑完、子进程关了）；"never"＝这家命令行本来就不能续接。
    用户自己关了“续接会话”的不管，照旧。"""
    if not b.get("continue_session"):
        return ""
    mode = b.get("mode")
    if mode == "cli":
        if not (b.get("cli_continue") or b.get("cli_continue_command")):
            return "never"
        return "" if st.cli_started else "lost"
    if mode == "acp":
        return "" if st.link is not None and st.link.session_id else "lost"
    return "" if st.history else "lost"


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


def to_inbox(image):
    """图片复制到工作目录下：命令行工具读自己目录里的文件不用额外授权。没图返回空。"""
    if image:      # 复制到工作目录下，命令行工具读自己目录里的文件不用额外授权
        import shutil
        from pathlib import Path
        inbox = Path.cwd() / "_inbox"; inbox.mkdir(exist_ok=True)
        dst = inbox / f"{int(time.time())}_{Path(image).name}"
        shutil.copy(image, dst); image = str(dst)
    return image


def _run_live(args, prompt, st, cwd):
    """边干活边收话的跑法；程序太旧不支持就返回 None，改用普通跑法。"""
    live = cli_live.LiveCli(args, cwd, on_text=st.on_text)
    def started(proc):
        st.proc = proc
        if st.stopped:                     # 刚启动就被叫停了
            proc.kill()
    st.live = live
    try:
        r = live.run(prompt, CLI_TIMEOUT, started)
    finally:
        st.live = None; st.proc = None
    return None if live.unsupported else r


def ask_cli(b, text, image, st=None):
    st = st or seat("")
    image = to_inbox(image)
    prompt = text if not image else text + "\n\n" + t("brain.read_image", path=image)
    going = b.get("continue_session") and st.cli_started
    build = lambda p: build_cli_args(b["cli_command"], p, b.get("cli_continue", ""), continuing=going,
                                     cont_command=b.get("cli_continue_command", ""))
    args = build(prompt)
    live = cli_live.live_args(build(cli_live.HOLE))
    try:
        r = _run_live(live, prompt, st, b.get("workdir") or None) if live else None
        if r is None:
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


CLI_TIMEOUT = 7200     # 一问最多做多久（秒）：要等 ComfyUI 出片，15 分钟不够（2026-12-15 用户定 2 小时）；真卡住用户按“停止”


def _run(args, st=None, cwd=None):
    # 桌宠用 pythonw 启动（没有黑窗口），这时再启动命令行程序 Windows 会给它新开一个黑窗口：明确叫它别开
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True,
                            encoding="utf-8", errors="replace", creationflags=flags, cwd=cwd)   # 在 AI 的工作文件夹里跑
    if st is not None:
        st.proc = proc                     # 用户点“停止”、或说了新的话时杀掉它
        if st.stopped:                     # 刚启动就被打断了
            proc.kill()
    try:
        out, err = proc.communicate(timeout=CLI_TIMEOUT)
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
            payload = dict(payload)
            detail = payload.pop("detail", "")                          # 交接卡：记下它做了什么（不往界面发，事件格式不变）
            if event == "brain.activity" and detail and (not st.tools or st.tools[-1] != detail):
                st.tools.append(detail)
            payload.setdefault("agent_id", _aid); payload.setdefault("turn_id", st.turn_id)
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
        lines += [f"[{_when(e)}{_name(e)}] {e['text'][:EXCERPT]}" + ("…" if len(e["text"]) > EXCERPT else "") for e in old]
        lines.append("")
    lines += [f"[{_when(e)}{_name(e)}] {e['text']}" for e in recent]
    return (head + "\n" if head else "") + t("brain.catchup", lines="\n".join(lines))


def _name(e):
    return t("brain.user_name") if e["who"] == "user" else e["who"]


def _when(e):
    """软件打的时间（2026-12-15 用户：时间由桌宠打，不靠 AI 自己报）。"""
    from cuddlepuff.brain.handoff import stamp
    s = stamp(e.get("time"))
    return s + " " if s else ""


def ask_one(b, st, text, image, post):
    """一个座位答一句（在后台线程里跑）。返回 (回答, ok, login_cmd)。"""
    try:
        if b["mode"] == "acp":
            try:
                link = get_acp(b, post, st)
                if st.stopped:             # 还没开口就被打断了
                    return t("brain.stopped"), True, ""
                ans = link.ask(text, image, new_session=not b.get("continue_session", True))
                if getattr(link, "loop_tripped", False):      # 防空转叫停的：告诉用户为什么停了
                    ans = (ans + "\n\n" if ans else "") + t("brain.loop_stopped")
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
    _state["live"] = set(); _state.pop("cut", None)     # live：还算数的几问（停止、换对话就清掉）
    takes_id = len(inspect.signature(get_settings).parameters) > 0

    def conf(aid):
        return (get_settings(aid) if takes_id else get_settings())["brain"]

    def intro_for(aid, st, b, worker=False):
        """开场白：第一次加入的 AI 拿交接卡 + 进度行规矩；技能目录/勾选技能照旧。
        干活的（执行模式被点名）不塞交接卡全文：能读硬盘的只给交接卡路径，要了解前情自己读（省 token）。"""
        intro = ""
        again = st.seen > 0 and forgets(b, st) == "never"      # 每问都是新会话的命令行：技能每次都要给
        if again:
            st.skills_sent = set()
        first = st.seen == 0
        if first:
            st.skills_sent = set()
            intro = t("brain.progress_rule", label=t("brain.progress_label"))
            if worker:
                if b.get("workdir") and b.get("mode") in ("acp", "cli"):
                    path = os.path.join(b["workdir"], handoff.FILE_NAME)
                    intro = t("brain.handoff_path", path=path) + "\n\n" + intro
            elif not st.recap:                             # 要补整段对话的，交接卡就不用了
                card = handoff.build(_log, t("brain.user_name"))
                if card:
                    intro = card + "\n\n" + intro
            if _state.get("carry"):                    # 收尾后：新会话开头带上那张小结（短）
                intro = _state["carry"] + "\n\n" + intro
            intro += "\n\n"
        # 技能库(2026-12-15 用户定)：第一次给目录，勾上的技能只给一次；
        # 能读硬盘的(ACP / 命令行)给路径，只能聊天的(API)给全文。
        if b.get("workdir"):
            rules, base, mark = group_rules.load(b["workdir"])
            if mark and mark not in st.skills_sent:            # 群规：一进来就给；改过的重新给
                if rules:
                    intro += t("brain.group_rules", text=rules) + "\n\n"
                st.skills_sent = {x for x in st.skills_sent if not x.startswith("\0rules:")} | {mark}
            on = list(dict.fromkeys(base + (b.get("skills_on") or [])))      # 群规里的基础技能不用勾
            sk, sent = skills.prompt_text(b["workdir"], on, b.get("mode") in ("acp", "cli"),
                                          already=st.skills_sent, first=first or again, t=t)
            if sk:
                intro += sk + "\n\n"
                st.skills_sent.update(sent)
        return intro

    def alive(turn_id):
        return turn_id in _state["live"]               # 按了“停止”、换了对话，就不再算数

    def turn(aid, prompt, image, turn_id, user=False):
        """问一家一次，记进群聊记录、写交接卡、发给对话窗口。返回回答（失败/停止返回 None）。
        user＝直接答用户的：排在它前面还没开始的旧一问作废，那句话已经并进新的里了。"""
        st = seat(aid)
        with st.gate:
            with _lock:
                if not alive(turn_id) or (user and st.want != turn_id):
                    st.skills_sent = set()             # 技能没交到，下次重新给
                    return None
                st.stopped = False; st.turn_id = turn_id; st.busy = True; st.runs += 1
            return answer(aid, st, prompt, image, turn_id, user)

    def answer(aid, st, prompt, image, turn_id, user):
        try:
            b = conf(aid)
            label = b.get("label", "")
            st.seen = len(_log)
            post("brain.agent", {"label": label, "agent_id": aid, "turn_id": turn_id})
            st.tools = []
            st.on_text = lambda s: post("brain.delta", {"text": s, "agent_id": aid, "turn_id": st.turn_id})
            took = len(st.unanswered) if user else 0; st.told = 0
            ans, ok, login = ask_one(b, st, prompt, image, post)
            turn_id = st.turn_id                               # 中途收过用户的话：回答接在那句话下面
            tools = list(st.tools[-30:])
            kept = ok and not st.stopped
            if kept:
                with _lock:
                    _log.append({"who": label, "agent_id": aid, "text": ans, "time": time.time(), "tools": tools})
                    st.seen = len(_log)
                    card = handoff.build(_log, t("brain.user_name"))
                handoff.write(b.get("workdir"), card)          # 交接卡写进工作文件夹，新加入的 AI 自己读
            if kept or not st.stopped:                         # 答完了，或出错（已经告诉用户了）
                with _lock:
                    st.unanswered = st.unanswered[max(took, st.told):]; st.told = 0
                    st.cut = ""
            else:
                st.skills_sent = set()                         # 没答完：技能可能没交到，下次重新给
            if tools:                                          # 这次读写了什么，交给对话窗口（先于 brain.reply 发）
                post("brain.tools", {"tools": tools, "agent_id": aid, "turn_id": turn_id})
            post("brain.reply", {"text": ans, "ok": ok, "login_cmd": login, "agent_id": aid, "turn_id": turn_id})
            return ans if kept else None
        finally:
            st.busy = False

    def tell(aid, text, image, turn_id):
        """它正忙：把用户的话送进去，手上的活不停。能送返回 True；这家不支持、或刚好收工，返回 False。"""
        st = seat(aid); live = st.live
        if not st.busy or live is None:
            return False
        image = to_inbox(image)
        msg = t("brain.midway", text=text) + ("\n\n" + t("brain.read_image", path=image) if image else "")
        if not live.say(msg):
            return False
        said = live.take()
        label = conf(aid).get("label", "")
        with _lock:
            old, st.turn_id = st.turn_id, turn_id
            st.told = len(st.unanswered)
            if said:
                _log.append({"who": label, "agent_id": aid, "text": said, "time": time.time()})
        post("brain.reply", {"text": said, "ok": True, "login_cmd": "", "agent_id": aid, "turn_id": old})   # 之前那格到此为止（没话就收掉）
        post("brain.agent", {"label": label, "agent_id": aid, "turn_id": turn_id})                           # 回答写在用户这句话下面
        return True

    def unseen_of(aid, st):
        return [e for e in _log[st.seen:] if not (e["who"] != "user" and e.get("agent_id") == aid)]   # 自己说的不补

    def reseat(st, b):
        """每次问之前先看：这一家的会话要是断了，当它第一次来——技能、规矩重新给，前面的对话也重新补。"""
        st.recap = (st.recap and st.seen == 0) or (st.seen > 0 and forgets(b, st) == "lost")   # 上次要补、还没补成的也算
        if st.recap:
            st.seen = 0

    def recap_block(st, b):
        """会话断了重开的：把用户之前的要求和各家说过的（包括它自己说的）补给它；没断返回空。"""
        old = drop_last_user(list(_log)) if st.recap else []
        return catchup_text(old, b.get("label", ""), []) + "\n\n" if old else ""

    def drop_last_user(entries):
        return entries[:-1] if entries and entries[-1]["who"] == "user" else entries   # 这句本身单独放最后

    def parallel(fns):
        """同时跑，等全部跑完。"""
        ths = [threading.Thread(target=fn, daemon=True) for fn in fns]
        for th in ths:
            th.start()
        for th in ths:
            th.join()

    def ask_single(aid, text, image, turn_id):
        st = seat(aid); b = conf(aid); reseat(st, b)
        unseen = [] if st.recap else drop_last_user(unseen_of(aid, st))
        prompt = (intro_for(aid, st, b) + recap_block(st, b)
                  + (catchup_text(unseen, b.get("label", ""), []) + "\n\n" if unseen else "") + text)
        turn(aid, prompt, image, turn_id, user=True)

    def prev_block(aid):
        """只附上一轮别家的回答（讨论里都是编号要点，短），不从头附；自己说过的在自己会话里，不重发。"""
        if seat(aid).recap:                      # 整段都补过了，不重复附
            return ""
        with _lock:
            prev = [e for e in teamwork.last_answers(_log) if e.get("agent_id") != aid]
        if not prev:
            return ""
        lines = "\n".join(f"[{teamwork.card_name(e['who']) or e['who']}] {e['text']}" for e in prev)
        return t("brain.others_last", lines=lines) + "\n\n" + t("brain.reply_rule") + "\n\n"

    def group_head(aid, st, targets):
        """第一次进群的，说一句你是谁、群里还有谁。"""
        if st.seen:
            return ""
        others = [conf(o).get("label", o) for o in targets if o != aid]
        return t("brain.group_intro", me=conf(aid).get("label", ""), others=", ".join(others)) + "\n\n"

    def ask_discuss(targets, who, text, image, turn_id):
        """讨论：同时发、不补课（这一轮天然互相看不见）；从第二轮起只附上一轮别家的编号要点。text：{哪家: 发给它的话}。"""
        prompts = {}
        for aid in who:                          # 先把每家的都拼好再同时发
            st = seat(aid); b = conf(aid); reseat(st, b)
            head = group_head(aid, st, targets)
            prompts[aid] = (intro_for(aid, st, b) + head + recap_block(st, b) + prev_block(aid)
                            + t("brain.discuss_rule") + "\n\n" + text[aid])
        parallel([lambda a=aid: turn(a, prompts[a], image, turn_id, user=True) for aid in who])

    def ask_direct(targets, aid, text, image, turn_id):
        """执行模式里用户开头点名了某一家：只发给它，附上一轮别家的，不加讨论规矩。"""
        st = seat(aid); b = conf(aid); reseat(st, b)
        prompt = intro_for(aid, st, b) + group_head(aid, st, targets) + recap_block(st, b) + prev_block(aid) + text
        turn(aid, prompt, image, turn_id, user=True)

    def ask_work(targets, lead, text, image, turn_id, summary=False):
        """执行：只问领头；领头用 @名字 派活；被点名的收任务单 + 这一轮已写的内容；交回后领头汇总，
        审核来回最多 MAX_DISPATCH 轮。summary＝用户要收尾，领头写小结，等用户说“可以”。"""
        names = {aid: teamwork.card_name(conf(aid).get("label", "")) or aid for aid in targets}
        mates = {a: n for a, n in names.items() if a != lead}
        rule = t("brain.lead_rule", team=", ".join(mates.values()))
        st = seat(lead); b = conf(lead); reseat(st, b)
        prompt = (intro_for(lead, st, b) + group_head(lead, st, targets) + recap_block(st, b) + prev_block(lead) + rule + "\n\n"
                  + (t("brain.summary_rule") + "\n\n" if summary else "") + text)
        ans = turn(lead, prompt, image, turn_id, user=True)
        if summary:
            _state["pending"] = (lead, ans) if ans else None
            return
        for _round in range(teamwork.MAX_DISPATCH):
            if ans is None or not alive(turn_id):
                return
            tasks = teamwork.parse_dispatch(ans, mates)
            if not tasks:
                return
            def work_one(aid, task):
                if seat(aid).busy:                         # 领头叫停它 / 改它的任务：手上的先停
                    cut_seats([seat(aid)], "new")
                ws = seat(aid); wb = conf(aid); reseat(ws, wb)   # 会话断了的：技能重新给；它只收任务单，不补聊天
                with _lock:
                    sofar = teamwork.this_turn(_log)          # 领头写的方案、队友交回的：审核的人要看得到
                ctx = t("brain.turn_so_far", lines="\n".join(f"[{_name(e)}] {e['text']}" for e in sofar)) + "\n\n" if sofar else ""
                p = intro_for(aid, ws, wb, worker=True) + ctx + t("brain.worker_rule", lead=names[lead]) + "\n\n" + task
                def hollow(a):
                    return a is not None and teamwork.empty_review(task, a, t("brain.review_words"), t("brain.pass_words"))
                a = turn(aid, p, "", turn_id)
                if hollow(a) and alive(turn_id):          # 光说“通过”、没有逐条表：退回重做一次
                    keeps = wb.get("continue_session") and not forgets(wb, ws)
                    a = turn(aid, ("" if keeps else p + "\n\n") + t("brain.review_redo"), "", turn_id)   # 不续接会话的：任务单一起重发
                    if hollow(a):
                        void.append(names[aid])
            void = []                                        # 退回后还是没交表的：告诉领头，这次审核不算数
            mark = len(_log); asked = {a for a, _ in tasks}
            parallel([lambda a=a, task=task: work_one(a, task) for a, task in tasks])
            if not alive(turn_id):
                return
            back = [e for e in _log[mark:] if e.get("agent_id") in asked]   # 只要这次派出去的人交回的；这期间用户和领头可能还在说别的
            if not back:
                return
            prompt = catchup_text(back, conf(lead).get("label", ""), []) + "\n\n" + t("brain.lead_report") + "\n\n" + rule
            if void:
                prompt = t("brain.review_void", names=", ".join(void)) + "\n\n" + prompt
            ans = turn(lead, prompt, "", turn_id)

    def settle(lead, turn_id):
        """用户确认了小结：存小结和原始讨论，各家开新会话，之后只带这张小结（2026-12-15 用户定）。"""
        lead_id, summary = _state.pop("pending", None) or (lead, "")
        b = conf(lead_id)
        with _lock:
            old = list(_log)
        path, raw = teamwork.save_summary(b.get("workdir"), summary, old, _name, stamp_of=_when)
        carry = t("brain.summary_head", raw=raw or "-") + "\n" + summary
        _state["carry"] = carry
        with _lock:
            _log.clear()
            _log.append({"who": b.get("label", ""), "agent_id": lead_id, "time": time.time(), "text": carry})
            card = handoff.build(_log, t("brain.user_name"))
        for s in _seats.values():
            s.stop(); s.stopped = False
            s.history.clear(); s.cli_started = False; s.seen = 0; s.recap = False
            s.unanswered = []; s.cut = ""
            if s.link is not None:
                s.link.session_id = None       # 下一句开新会话
        handoff.write(b.get("workdir"), card)
        fresh_memory(list(_seats.values()))
        post("brain.reply", {"text": t("brain.settled", path=path or "-", raw=raw or "-"), "ok": True, "login_cmd": "",
                             "agent_id": "", "turn_id": turn_id})

    def cut_seats(seats, how):
        """停下这几家手上的活，返回真正停了的名字。how："stop"＝用户按停止；"new"＝被新的话切断。
        刚好卡在启动那一下的，隔一会儿再停一次。"""
        with _lock:
            cut = [(s, s.runs) for s in seats if s.busy]
            for s, _ in cut:
                s.cut = how
        for s, _ in cut:
            s.stop()
        def again():
            for gap in (0.5, 1, 3):
                time.sleep(gap)
                for s, n in cut:
                    if s.busy and s.runs == n:
                        s.stop()
        if cut:
            threading.Thread(target=again, daemon=True).start()
        return [card_of(s.agent_id) for s, _ in cut]

    def card_of(aid):
        return teamwork.card_name(conf(aid).get("label", "")) or aid or "AI"

    def before(aid, names):
        """这句话前面要交代的：上一件事是怎么断的、还有哪几句没答完、谁还在干活。names：最近一次“停止”停了谁。"""
        st = seat(aid)
        lines = "\n".join("- " + x for x in st.unanswered) or "-"
        if names or st.cut == "stop":
            note = t("brain.was_stopped", names=", ".join(dict.fromkeys(names)) or card_of(aid), lines=lines) + "\n\n"
        elif st.cut or st.unanswered:
            note = t("brain.interrupted", lines=lines) + "\n\n"
        else:
            note = ""
        return note

    def still_busy(but):
        names = [card_of(s.agent_id) for s in list(_seats.values()) if s.busy and s.agent_id not in but]
        return t("brain.mates_busy", names=", ".join(names)) + "\n\n" if names else ""

    def on_ask(text, image="", targets=None, turn_id="", speak=True, mode="work", lead=""):   # speak 给对话窗口用，大脑不管
        """用户的话马上送进去（2026-12-15 用户定）：不排队，也不打断手上的活。
        - 只送给该收的那家：点了名的只给它；没点名的，执行模式给领头，讨论模式给每家。别家照常干活。
        - 那家闲着：马上答。正忙又能中途收话：直接送进去，它自己判断要不要停。
        - 正忙又不支持中途收话：只停它手上这一步，马上看这句话，再从断的地方接着做（同一段会话，不丢前文）。
        - 整句话就是“停”：等于按停止按钮，所有人全停。"""
        targets = [a for a in (targets or [""])] or [""]
        if teamwork.only_stop(text, t("brain.stop_words")) and any(s.busy for s in list(_seats.values())):
            with _lock:
                _log.append({"who": "user", "agent_id": "", "text": text, "time": time.time()})
            bus.publish("brain.stop")
            return
        with _lock:
            _state["epoch"] += 1
            turn_id = turn_id or str(_state["epoch"])
            _state["live"].add(turn_id)
        boss = teamwork.pick_lead(targets, lead)
        names = {aid: card_of(aid) for aid in targets}
        approve = wrap = False; who = ""
        if len(targets) > 1:
            approve = bool(_state.get("pending")) and teamwork.has_word(text, t("brain.approve_words"), short=12)
            who = teamwork.addressed(text, names, boss, t("brain.lead_word"))
            wrap = teamwork.has_word(text, t("brain.wrap_words")) or bool(_state.get("pending"))
        talk = len(targets) > 1 and mode == "discuss" and not wrap
        to = [who] if who and not wrap else (targets if talk or len(targets) <= 1 else [boss])
        if approve:
            to = []
        stopped = _state.pop("cut", [])
        note, left = {}, []
        for aid in to:
            st = seat(aid)
            busy = still_busy(to)
            with _lock:
                st.unanswered.append(text)
            if not wrap and tell(aid, busy + text, image, turn_id):
                continue                                  # 送进去了，它手上的活没停
            cut_seats([st], "new")
            with _lock:
                st.unanswered.pop()
            note[aid] = before(aid, stopped) + busy
            with _lock:
                st.unanswered.append(text); st.want = turn_id
            left.append(aid)
        with _lock:
            _log.append({"who": "user", "agent_id": "", "text": text, "time": time.time()})
        if approve:
            job = lambda: settle(boss, turn_id)
        elif not left:
            return
        elif len(targets) <= 1:
            job = lambda: ask_single(targets[0], note[targets[0]] + text, image, turn_id)
        elif talk:
            _state["pending"] = None
            job = lambda: ask_discuss(targets, left, {a: note[a] + text for a in left}, image, turn_id)
        elif who and who != boss and not wrap:
            job = lambda: ask_direct(targets, who, note[who] + text, image, turn_id)
        else:
            job = lambda: ask_work(targets, boss, note[boss] + text, image, turn_id, summary=wrap)
        threading.Thread(target=job, daemon=True).start()
    bus.subscribe("brain.ask", on_ask)

    def on_stop():                   # 用户点了“停止”＝总开关：所有人手上的活全停，没开始的也不做了
        with _lock:
            _state["epoch"] += 1; _state["live"].clear()
        _state["cut"] = _state.get("cut", []) + cut_seats(list(_seats.values()), "stop")      # 下一句话带上：停了谁
    bus.subscribe("brain.stop", on_stop)

    def on_permission_answer(request_id, option_id):
        for s in list(_seats.values()):
            if s.link is not None:
                s.link.answer_permission(request_id, option_id)
    bus.subscribe("ui.permission_answer", on_permission_answer)

    def on_chat_switched(history):   # 对话窗口换了一段对话（新对话 / 回到旧的）：座位重开，记录换成那段对话
        with _lock:
            _state["epoch"] += 1; _state["live"].clear()
        cut_seats(list(_seats.values()), "stop")
        _state.pop("cut", None)      # 上一段对话的，不带过来
        _state.pop("pending", None)  # 等确认的小结不跟到别的对话里
        _state.pop("carry", None)
        with _lock:
            _log.clear()
            for m in history:
                _log.append({"who": "user" if m["role"] == "user" else (m.get("agent") or "AI"),
                             "agent_id": m.get("agent_id", ""), "text": m["text"], "time": m.get("time"),
                             "tools": m.get("tools") or []})
            for s in _seats.values():
                s.stop()                 # stopped 留着：被停的那一问显示“已停止”，不显示成出错；下一问开始时会清掉
                s.history.clear(); s.cli_started = False; s.seen = 0; s.recap = False
                s.unanswered = []; s.cut = ""
                if s.link is not None:
                    s.link.session_id = None       # 子进程留着，下一问开新会话
        fresh_memory(list(_seats.values()))
    bus.subscribe("chat.switched", on_chat_switched)

    def on_free_vram(agent_id):
        """本地模型（Strata）把显存腾出来给 ComfyUI，服务不关；下次有人问它会自己装回去（2026-12-15 用户）。
        用 Strata 自带的 POST /unload（它的说明书 DETAILS.md）；正在答题时等它这一轮答完（?wait=1，最多 300 秒）。"""
        def work():
            base = (conf(agent_id).get("base_url") or "").strip().rstrip("/")
            if base.endswith("/v1"):
                base = base[:-3]
            try:
                req = urllib.request.Request(base + "/unload?wait=1", data=b"{}", method="POST",
                                             headers={"Content-Type": "application/json"})
                with urllib.request.urlopen(req, timeout=320):
                    pass
                msg = t("vram.freed")
            except urllib.error.HTTPError as e:
                msg = t("vram.busy") if e.code == 409 else t("vram.unsupported")
            except Exception:
                msg = t("vram.not_running")
            post("avatar.say", {"text": msg})
        threading.Thread(target=work, daemon=True).start()
    bus.subscribe("ui.free_vram", on_free_vram)

    def fresh_memory(seats):
        """会话重开了：记忆进度归零（报进度的只有一直开着子进程的接法）。"""
        for s in seats:
            if s.link is not None:
                post("brain.memory", {"percent": 0, "agent_id": s.agent_id, "turn_id": ""})

    def on_clear_memory(agent_id):
        """只清这一家的记忆（2026-12-16 用户定）：正忙就先停下，下一句开新会话，重新拿到群规、技能和交接卡。
        别家、聊天窗口里的记录、文件都不动。"""
        st = seat(agent_id)
        def work():
            with _lock:
                st.want = ""                         # 还没开始的旧一问也不做了
            cut_seats([st], "stop")
            with st.gate:                            # 等它手上那一问收完尾
                with _lock:
                    st.history.clear(); st.cli_started = False; st.seen = 0; st.recap = False
                    st.unanswered = []; st.told = 0; st.cut = ""; st.skills_sent = set()
                    if st.link is not None:
                        st.link.session_id = None    # 子进程留着，下一问开新会话
            fresh_memory([st])
            post("avatar.say", {"text": t("memory.cleared", name=card_of(agent_id))})
        threading.Thread(target=work, daemon=True).start()
    bus.subscribe("ui.clear_memory", on_clear_memory)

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
