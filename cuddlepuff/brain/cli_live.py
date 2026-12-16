"""命令行 AI 边干活边收话（2026-12-15 用户定：打的字马上送进去，不排队，也不打断手上的活）。
目前只有 Claude Code 支持：claude -p 的 stream-json 输入，干活中途写进去的话，它在两步之间就会读到。
不用 Qt、不碰总线；只给 brain 用。一个 LiveCli 管一次运行：run() 在后台线程里跑到结束，say() 可在任何线程调用。"""
import json, os, subprocess, threading
from pathlib import Path

PROGRAMS = ("claude",)          # 支持中途收话的程序名
HOLE = "\x00prompt\x00"         # 拆命令时先占住“问题”的位置
OWN_FLAGS = ("--input-format", "--output-format")       # 用户自己指定了格式的，照用户的来
EXTRA = ["--input-format", "stream-json", "--output-format", "stream-json", "--verbose", "--replay-user-messages"]


def live_args(args):
    """能中途收话的：返回改好的参数（问题改从输入口送）；不能的返回 None。args 里问题的位置是 HOLE。"""
    if not args or Path(args[0]).stem.lower() not in PROGRAMS or args.count(HOLE) != 1:
        return None
    if not any(a in ("-p", "--print") for a in args) or any(a.split("=")[0] in OWN_FLAGS for a in args):
        return None
    return [a for a in args if a != HOLE] + EXTRA


class LiveCli:
    def __init__(self, args, cwd=None, on_text=None):
        self.args, self.cwd, self.on_text = args, cwd, on_text or (lambda s: None)
        self.proc = None
        self._lock = threading.Lock()
        self._waiting = 0        # 送进去了、它还没读到的话有几句
        self._tasks = False      # 它有没有在后台等的活（如等 ComfyUI 出片）
        self._open = False       # 输入口还开着，能收话
        self._live = False       # 中途收过话：之后它说的每一段都马上给用户看
        self._shown = []         # 已经给用户看过的几段（从上次 take 起）
        self.unsupported = False # 程序太旧，不认识这几个参数

    def say(self, text):
        """把用户的话送进去。返回 False＝它已经收工，收不了了。"""
        with self._lock:
            if not self._open:
                return False
            try:
                self._write(text)
            except (OSError, ValueError):
                self._open = False
                return False
            self._live = True
            return True

    def take(self):
        """取走到现在为止给用户看过的文字；之后的算新的一段。"""
        with self._lock:
            s, self._shown = "\n\n".join(self._shown), []
            return s

    def _write(self, text):
        self.proc.stdin.write(json.dumps({"type": "user", "message": {"role": "user", "content": [{"type": "text", "text": text}]}}) + "\n")
        self.proc.stdin.flush()
        self._waiting += 1

    def _show(self, text):
        with self._lock:
            lead = "\n\n" if self._shown else ""
            self._shown.append(text)
        self.on_text(lead + text)

    def run(self, prompt, timeout, started=None):
        """送第一句，读到它收工为止。返回 CompletedProcess（stdout＝回答）。started(proc)：进程起来后叫一下。"""
        flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
        self.proc = subprocess.Popen(self.args, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     text=True, encoding="utf-8", errors="replace", creationflags=flags, cwd=self.cwd)
        if started is not None:
            started(self.proc)
        timer = threading.Timer(timeout, self.proc.kill); timer.daemon = True; timer.start()
        last, bad, other, events = "", False, [], 0
        try:
            with self._lock:
                try:
                    self._write(prompt); self._open = True
                except (OSError, ValueError):
                    pass                                   # 一启动就退了：下面读它留下的报错
            for line in self.proc.stdout:
                try:
                    e = json.loads(line)
                    kind = e.get("type")
                except (ValueError, AttributeError):
                    other.append(line); continue
                events += 1
                if kind == "system" and e.get("subtype") == "background_tasks_changed":
                    self._tasks = bool(e.get("tasks"))
                elif kind == "user" and e.get("isReplay"):
                    with self._lock:
                        self._waiting = max(0, self._waiting - 1)
                elif kind == "assistant" and self._live and not e.get("parent_tool_use_id"):
                    for c in (e.get("message") or {}).get("content") or []:
                        if isinstance(c, dict) and c.get("type") == "text" and c.get("text", "").strip():
                            self._show(c["text"].strip())
                elif kind == "result":
                    last, bad = (e.get("result") or "").strip(), bool(e.get("is_error"))
                    if not last and bad:
                        last = "; ".join(map(str, e.get("errors") or [])) or str(e.get("subtype") or "")
                    if self._tasks and last and not self._live:
                        self._show(last)                   # 还有后台的活在等：这段先给用户看，不等到最后
                    with self._lock:
                        if self._waiting <= 0 and not self._tasks:
                            self._open = False             # 没有要读的话、也没有在等的活：收工
                    if not self._open:
                        try:
                            self.proc.stdin.close()
                        except OSError:
                            pass
            code = self.proc.wait()
        finally:
            timer.cancel()
            with self._lock:
                self._open = False
        err = "".join(other).strip()
        self.unsupported = code != 0 and events == 0 and "unknown option" in err.lower()
        with self._lock:
            shown = list(self._shown)
        if shown and last and last not in shown:
            shown.append(last)
        if code == 0 and bad:
            code = 1
        return subprocess.CompletedProcess(self.args, code, "\n\n".join(shown) or last, (last if bad else "") or err)
