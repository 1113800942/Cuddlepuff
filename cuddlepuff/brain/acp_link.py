"""brain 的第三种插头：ACP（Agent Client Protocol，Apache-2.0 的 agent-client-protocol 包）。
桌宠起一个命令行 AI 的“ACP 模式”子进程（如 grok agent stdio），一直开着，用同一个会话来回问：
- 回答一边生成一边交回（brain.delta）
- 它在用什么工具、在想什么交回（brain.activity）
- 要你同意的操作交回（brain.permission），等界面回 ui.permission_answer
- 停止（brain.stop）就叫它取消这一轮
不用 Qt。自己开一个后台线程跑 asyncio；对外的方法都是普通函数，可在任何线程调用。"""
import asyncio, base64, logging, mimetypes, os, threading, uuid, time
from pathlib import Path


class _QuietUnknownNotices(logging.Filter):
    """有的连接小程序（如 codex-acp）会发 ACP 规范以外的通知（quota/status_update），SDK 不认识就在日志里打一大段报错。
    这些通知我们本来就用不上：不记。别的报错照常记。"""
    def filter(self, record):
        return not (record.getMessage().startswith("Unhandled error while handling notification")
                    and record.exc_info and "method_not_found" in repr(record.exc_info[1]).lower().replace(" ", "_")
                    or "Unhandled error while handling notification method=quota/" in record.getMessage())


logging.getLogger("acp.connection").addFilter(_QuietUnknownNotices())


class AcpLink:
    def __init__(self, args, post, env=None, cwd=None, log_path=None):
        """args：启动命令拆好的参数（第一个是程序）；post(event, payload) 把事件交回界面线程。"""
        self.args, self.post, self.env, self.cwd, self.log_path = list(args), post, env, cwd, log_path
        self.loop = asyncio.new_event_loop()
        self.thread = threading.Thread(target=self.loop.run_forever, daemon=True)
        self.thread.start()
        self.conn = self.proc = self.session_id = None
        self.can_image = False
        self._pending = {}          # 等用户回答的权限请求：request_id -> asyncio.Future
        self.options = []           # 这家报上来的可选项（模型、思考深度）：[{id, name, category, current, choices:[[值, 名字]]}]
        self.prefs = {}             # 用户选过的：{选项 id: 值}，开新会话后自动设回去
        self._text = []             # 这一轮回答已收到的文字
        self._log = None
        self._tool_titles = {}      # 防空转：tool_call_id -> 标题
        self._tool_desc = {}        # 权限弹窗：tool_call_id -> “做什么 + 对哪个文件”
        self._fails = {}            # 防空转：自上次有工具成功以来，每种操作失败了几次
        self.loop_tripped = False   # 这一轮因为空转被桌宠叫停了
        self._fail_total = 0; self._fail_at = -1e9      # 这一轮一共失败几次、上一次失败的时刻（判断是不是同一批）
        self._now = time.monotonic

    # ---- 对外（任何线程）----
    def ask(self, text, image="", new_session=False, timeout=1800):
        """问一句，等这一轮结束，返回完整回答。中途 cancel() 也会正常返回（已收到的部分）。"""
        fut = asyncio.run_coroutine_threadsafe(self._ask(text, image, new_session), self.loop)
        return fut.result(timeout)

    def cancel(self):
        if self.conn is not None and self.session_id:
            asyncio.run_coroutine_threadsafe(self._cancel(), self.loop)

    def list_options(self, timeout=60):
        """连上、开好会话，返回这家能选的模型 / 思考深度（右键菜单“模型”用）。"""
        return asyncio.run_coroutine_threadsafe(self._ensure(), self.loop).result(timeout)

    def set_option(self, config_id, value, timeout=30):
        """换模型 / 思考深度：记下来（以后开新会话也用它），当前会话马上换。"""
        self.prefs[config_id] = value
        async def go():
            await self._ensure()
            await self._apply(config_id, value)
            return self.options
        return asyncio.run_coroutine_threadsafe(go(), self.loop).result(timeout)

    def answer_permission(self, request_id, option_id):
        """option_id 为空＝拒绝（取消这次请求）。"""
        def done():
            f = self._pending.pop(request_id, None)
            if f is not None and not f.done():
                f.set_result(option_id)
        self.loop.call_soon_threadsafe(done)

    def close(self):
        async def _close():
            for f in self._pending.values():
                if not f.done():
                    f.set_result("")
            try:
                if self.conn is not None:
                    await self.conn.close()
            except Exception:
                pass
            if self.proc is not None and self.proc.returncode is None:
                try:
                    self.proc.kill()
                except Exception:
                    pass
        try:
            asyncio.run_coroutine_threadsafe(_close(), self.loop).result(5)
        except Exception:
            pass
        self.loop.call_soon_threadsafe(self.loop.stop)
        if self._log:
            try:
                self._log.close()
            except Exception:
                pass

    # ---- 后台 ----
    async def _start(self):
        from acp import PROTOCOL_VERSION, connect_to_agent
        from acp.schema import ClientCapabilities, Implementation
        flags = 0x08000000 if os.name == "nt" else 0      # CREATE_NO_WINDOW：不弹黑窗口
        err = asyncio.subprocess.DEVNULL
        if self.log_path:
            Path(self.log_path).parent.mkdir(parents=True, exist_ok=True)
            self._log = open(self.log_path, "ab"); err = self._log
        env = dict(os.environ); env.update(self.env or {})
        self.proc = await asyncio.create_subprocess_exec(
            *self.args, stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=err,
            env=env, cwd=self.cwd, limit=16 * 1024 * 1024, creationflags=flags)
        self.conn = connect_to_agent(_client_class()(self), self.proc.stdin, self.proc.stdout)
        r = await self.conn.initialize(protocol_version=PROTOCOL_VERSION, client_capabilities=ClientCapabilities(),
                                       client_info=Implementation(name="cuddlepuff", title="Cuddlepuff", version="0.2"))
        caps = getattr(r, "agent_capabilities", None)
        pc = getattr(caps, "prompt_capabilities", None) if caps else None
        self.can_image = bool(getattr(pc, "image", False)) if pc else False

    async def _ensure(self):
        if self.conn is None or (self.proc is not None and self.proc.returncode is not None):
            self.conn = None; self.session_id = None
            await self._start()
        if not self.session_id:
            await self._new_session()
        return self.options

    async def _new_session(self):
        s = await self.conn.new_session(mcp_servers=[], cwd=self.cwd or str(Path.home()))
        self.session_id = s.session_id
        self.post("brain.memory", {"percent": 0})          # 新会话：从空的开始
        self.options = parse_options(getattr(s, "config_options", None))
        for cid, val in list(self.prefs.items()):        # 用户选过的模型：新会话也用它
            await self._apply(cid, val)

    async def _apply(self, config_id, value):
        opt = next((o for o in self.options if o["id"] == config_id), None)
        if opt is None or not any(c[0] == value for c in opt["choices"]) or opt["current"] == value:
            return
        try:
            r = await self.conn.set_config_option(config_id=config_id, session_id=self.session_id, value=value)
            new = parse_options(getattr(r, "config_options", None)) if r is not None else []
            if new:
                self.options = new
            else:
                opt["current"] = value
        except Exception as e:
            print(f"[acp] set {config_id}={value} failed: {e}", flush=True)

    async def _ask(self, text, image, new_session):
        from acp.schema import TextContentBlock, ImageContentBlock
        if self.conn is None or (self.proc is not None and self.proc.returncode is not None):
            self.conn = None; self.session_id = None
            await self._start()
        if new_session or not self.session_id:
            await self._new_session()
        blocks = [TextContentBlock(type="text", text=text)]
        if image:
            if self.can_image:
                data = base64.b64encode(Path(image).read_bytes()).decode()
                mime = mimetypes.guess_type(image)[0] or "image/png"
                blocks.append(ImageContentBlock(type="image", data=data, mime_type=mime))
            else:
                blocks[0] = TextContentBlock(type="text", text=text + "\n\n" + image)
        self._text = []
        self._tool_titles = {}; self._tool_desc = {}; self._fails = {}; self.loop_tripped = False
        self._fail_total = 0; self._fail_at = -1e9
        res = await self.conn.prompt(session_id=self.session_id, prompt=blocks)
        self.stop_reason = getattr(res, "stop_reason", "")
        return "".join(self._text).strip()

    async def _cancel(self):
        for f in list(self._pending.values()):
            if not f.done():
                f.set_result("")
        try:
            await self.conn.cancel(session_id=self.session_id)
        except Exception:
            pass

    def _tool_result(self, call_id, title, status):
        """防空转（2026-12-15：本地模型被拒后同一个操作反复重试一百多次）：自上次有工具成功以来，
        同一种操作失败 SAME_FAIL_LIMIT 次、或一共失败 ANY_FAIL_LIMIT 次，就叫它停下这一轮。对所有 ACP 家都生效。
        它一口气发出的几个操作前后脚失败（间隔不到 BATCH_GAP 秒），只算一次：它还没来得及看到结果、换做法
        （2026-12-15：Strata 一次开五个技能，前三个失败就被叫停）。总数到 HARD_FAIL_LIMIT 仍然停，防止飞快地空转。"""
        if title:
            self._tool_titles[call_id] = title
        if status == "completed":
            self._fails = {}; self._fail_total = 0
        elif status == "failed" and not self.loop_tripped:
            key = self._tool_titles.get(call_id) or title or "?"
            now = self._now(); batch = now - self._fail_at < BATCH_GAP
            self._fail_at = now; self._fail_total += 1
            if not batch:
                self._fails[key] = self._fails.get(key, 0) + 1
            if (self._fails.get(key, 0) >= SAME_FAIL_LIMIT or sum(self._fails.values()) >= ANY_FAIL_LIMIT
                    or self._fail_total >= HARD_FAIL_LIMIT):
                self.loop_tripped = True
                self.post("brain.activity", {"kind": "tool", "title": key, "status": "failed"})   # 为什么停，回答末尾另有一句说明
                asyncio.ensure_future(self._cancel())

    async def _permission(self, tool_call, options):
        rid = uuid.uuid4().hex[:10]
        fut = self.loop.create_future(); self._pending[rid] = fut
        # 请求里只带编号、没有内容的（DeepSeek Harness）：用这个工具开始时记下的“做什么 + 对哪个文件”
        title = _describe(tool_call) or self._tool_desc.get(getattr(tool_call, "tool_call_id", ""), "")
        self.post("brain.permission", {
            "request_id": rid, "title": title,
            "options": [{"id": o.option_id, "name": o.name, "kind": o.kind} for o in options]})
        return await fut


WANTED = ("model", "thought_level")
SAME_FAIL_LIMIT = 3     # 同一种操作连续失败几次就停（用户 2026-12-15 同意：3 次）
ANY_FAIL_LIMIT = 6      # 换着花样失败（标题不同）一共几次就停
BATCH_GAP = 0.3         # 两次失败隔不到这么多秒＝同一批发出来的，只算一次（AI 看到结果再重试，至少要想一会儿）
USABLE = 0.75           # 上下文用到几成就答不出来了：实测 Strata（经 DeepSeek Harness）131072 用到约 99000 只剩 1 个字的位置（2026-12-16）
HARD_FAIL_LIMIT = 20    # 不管是不是同一批，连着失败这么多次一定停


def memory_percent(used, size):
    """记忆用了百分之几：100＝再说就答不出来了，不是模型标的总长度。"""
    return min(100, round(100 * (used or 0) / (size * USABLE))) if size else 0


def parse_options(config_options):
    """ACP 会话报上来的可选项里，只要“模型”和“思考深度”这两类、而且是下拉选择的。"""
    out = []
    for o in config_options or []:
        cat = getattr(o, "category", None)
        cat = getattr(cat, "value", cat)
        if getattr(o, "type", "") != "select" or (cat not in WANTED and "model" not in (o.id or "").lower()):
            continue
        choices = []
        for item in getattr(o, "options", None) or []:
            if hasattr(item, "options"):                  # 分组的：摊平
                choices += [[x.value, x.name] for x in item.options]
            else:
                choices.append([item.value, item.name])
        out.append({"id": o.id, "name": o.name, "category": cat or "model",
                    "current": getattr(o, "current_value", ""), "choices": choices})
    return out


def _title(tc):
    t = getattr(tc, "title", None) or ""
    if not t:
        k = getattr(tc, "kind", None) or ""
        t = str(getattr(k, "value", k))
    return t


def _describe(tc):
    """权限弹窗用：做什么 + 对哪个文件 / 命令，让用户知道在批准什么；没有对象就只有标题。"""
    t = _title(tc)
    raw = getattr(tc, "raw_input", None) or {}
    what = ""
    if isinstance(raw, dict):
        what = next((str(raw[f]) for f in ("file_path", "path", "command", "url") if raw.get(f)), "")
    if not what:
        locs = getattr(tc, "locations", None) or []
        what = str(getattr(locs[0], "path", "")) if locs else ""
    return (t + ": " + what if t and what else (what or t))[:200]


def _client_class():
    from acp import Client

    class _Client(Client):
        """ACP 的“客户端”一侧：收对方发来的更新、权限请求。
        文件、终端我们不代办（初始化时没声明这些能力，对方用自己的工具）。"""
        def __init__(self, link):
            self.link = link

        async def session_update(self, session_id, update, **kw):
            kind = getattr(update, "session_update", "")
            post = self.link.post
            if kind == "agent_message_chunk":
                text = getattr(getattr(update, "content", None), "text", "") or ""
                if text:
                    self.link._text.append(text)
                    post("brain.delta", {"text": text})
            elif kind == "usage_update":              # 这段对话装了多少（有的家不报）
                post("brain.memory", {"percent": memory_percent(getattr(update, "used", 0), getattr(update, "size", 0))})
            elif kind == "agent_thought_chunk":
                post("brain.activity", {"kind": "thought", "title": "", "status": "in_progress"})
            elif kind == "tool_call":
                st = getattr(update, "status", "") or "in_progress"
                st = getattr(st, "value", st)
                desc = _describe(update)
                self.link._tool_desc[getattr(update, "tool_call_id", "")] = desc
                post("brain.activity", {"kind": "tool", "title": _title(update), "status": st, "detail": desc})   # detail：交接卡记“做了什么”
                self.link._tool_result(getattr(update, "tool_call_id", ""), _title(update), st)
            elif kind == "tool_call_update":
                st = getattr(update, "status", "") or ""
                st = getattr(st, "value", st)
                title = getattr(update, "title", "") or ""
                if title or st in ("completed", "failed"):
                    post("brain.activity", {"kind": "tool", "title": title, "status": st or "in_progress"})
                self.link._tool_result(getattr(update, "tool_call_id", ""), title, st)

        async def request_permission(self, session_id, tool_call, options, **kw):
            from acp.schema import RequestPermissionResponse, AllowedOutcome, DeniedOutcome
            chosen = await self.link._permission(tool_call, options)
            if chosen:
                return RequestPermissionResponse(outcome=AllowedOutcome(optionId=chosen))
            return RequestPermissionResponse(outcome=DeniedOutcome())

    return _Client
