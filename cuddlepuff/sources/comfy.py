"""ComfyUI 陪跑：每 1.5 秒查一次 ComfyUI 的 /api/jobs（只读，本机地址可在设置里改）。
ComfyUI 的实时进度只推给提交任务的那个网页，外部拿不到，所以进度条按“同类任务以往用时”估算，标明是估计。
发出：avatar.progress（跑的时候）、task.done（成功）、task.error（失败，附报错和日志末尾）。
ComfyUI 没开时安静等待，开了自动连上。"""
import json, threading, time, urllib.request
from cuddlepuff.i18n import t

POLL = 1.0          # 每秒看一次：运行时间一秒一秒地走


def _get(base, path, timeout=4):
    with urllib.request.urlopen(base.rstrip("/") + path, timeout=timeout) as r:
        return json.loads(r.read())


def summarize_error(hist):
    """从 /history/{id} 里取出出错节点和报错信息。"""
    for kind, data in (hist.get("status") or {}).get("messages", []):
        if kind == "execution_error":
            tb = "".join(data.get("traceback") or [])[-1500:]
            return t("comfy.node_error", node=data.get("node_type"), id=data.get("node_id"), msg=data.get("exception_message", "").strip()), tb
    return t("comfy.failed_no_detail"), ""


class Watcher:
    def __init__(self, get_settings, post):
        self._get_settings = get_settings
        self._post = post
        self._seen = {}          # job id -> 上次看到的状态
        self._began = {}         # job id -> 我们第一次看到它在跑的时间（ComfyUI 跑的时候有时不给开始时间）
        self._stop = False

    def start(self):
        threading.Thread(target=self._loop, daemon=True).start()

    def stop(self):
        self._stop = True

    def _loop(self):
        first = True
        while not self._stop:
            c = self._get_settings()["comfy"]
            if not c.get("enabled", True):
                time.sleep(3); continue
            try:
                jobs = _get(c["url"], "/api/jobs?limit=10")["jobs"]
                self._tick(c, jobs, first); first = False
            except Exception:
                pass             # ComfyUI 没开或暂时连不上：安静等
            time.sleep(POLL)

    def _tick(self, c, jobs, first):
        now = time.time() * 1000
        for j in jobs:
            jid, st = j["id"], j["status"]
            old = self._seen.get(jid)
            self._seen[jid] = st
            if first or old == st:
                continue          # 刚启动时已结束的任务不报
            if st == "completed" and old in ("in_progress", "pending", None):
                secs = (j.get("execution_end_time", now) - j.get("execution_start_time", now)) / 1000
                self._post("task.done", {"source": "comfyui", "summary": t("comfy.done_summary", m=int(secs // 60), s=int(secs % 60))})
            elif st == "failed":
                try:
                    msg, tb = summarize_error(_get(c["url"], f"/history/{jid}").get(jid, {}))
                except Exception:
                    msg, tb = t("comfy.failed"), ""
                self._post("task.error", {"source": "comfyui", "message": msg, "log_tail": tb or self._log_tail(c)})
        running = [j for j in jobs if j["status"] == "in_progress"]
        if running:
            j = running[0]
            began = j.get("execution_start_time") or self._began.setdefault(j["id"], now)   # 没给开始时间：从我们看到它在跑算起
            el = max(0.0, (now - began) / 1000)
            pend = sum(1 for x in jobs if x["status"] == "pending")
            label = t("comfy.running", mm=int(el // 60), ss=f"{int(el % 60):02d}") + (t("comfy.queued", n=pend) if pend else "")
            # 用户 2026-12-11 定：不要“估计”进度，只显示从开始跑到现在的运行时间（进度条只做来回滑动的“在跑”动画）
            self._post("avatar.progress", {"value": -1.0, "label": label})
            self._running = True
        elif getattr(self, "_running", False):
            self._running = False
            self._post("avatar.progress", {"value": 1.0, "label": ""})

    def _log_tail(self, c):
        try:
            with urllib.request.urlopen(c["url"].rstrip("/") + "/internal/logs", timeout=4) as r:
                return r.read().decode("utf-8", "replace")[-1500:]
        except Exception:
            return ""
