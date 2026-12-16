"""“腾出显存”（2026-12-15 用户）：本地模型卡右键一点，让 Strata 用它自带的 POST /unload 把模型卸下，服务不关。"""
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from cuddlepuff import brain, bus, contracts, i18n


def _serve(status):
    hits = []
    class H(BaseHTTPRequestHandler):
        def do_POST(self):
            hits.append(self.path); self.send_response(status); self.end_headers(); self.wfile.write(b"{}")
        def log_message(self, *a):
            pass
    srv = HTTPServer(("127.0.0.1", 0), H)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    return srv, hits


def _run(base_url):
    i18n.set_language("zh")
    bus.reset(); said, done = [], threading.Event()
    def post(e, p):
        contracts.check(e, p)
        if e == "avatar.say":
            said.append(p["text"]); done.set()
    brain.start(lambda aid: {"brain": {"base_url": base_url, "label": "Strata"}}, post)
    bus.publish("ui.free_vram", agent_id="s")
    assert done.wait(10)
    return said[-1]


def test_free_vram_calls_unload():
    srv, hits = _serve(200)
    msg = _run(f"http://127.0.0.1:{srv.server_port}/v1")
    assert hits == ["/unload?wait=1"], hits
    assert msg in i18n.all_values("vram.freed"), msg          # 哪种界面语言都行（别的测试可能换过语言）
    srv.shutdown()


def test_free_vram_busy_and_not_running():
    srv, _ = _serve(409)
    assert _run(f"http://127.0.0.1:{srv.server_port}")  in i18n.all_values("vram.busy")
    srv.shutdown()
    assert _run("http://127.0.0.1:9")  in i18n.all_values("vram.not_running")
