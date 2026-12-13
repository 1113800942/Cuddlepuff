"""avatar 模块：在网页组件里跑 Anime2.5DRig（vendor 原样），显示角色。
对外只听 bus 消息：avatar.set_character、avatar.set_state（表演层待做）。
角色画在 PSD 里的大小不统一时，可在 characters/<角色>/display.json 写显示大小（不改 PSD，见 fit_of）。"""
import functools, http.server, threading
from pathlib import Path
from cuddlepuff import bus

ROOT = Path(__file__).resolve().parents[2]          # 项目根目录
RIG = "vendor/Anime2.5DRig/index.html"
_server = None


def start_server():
    """本机只读小服务：让网页能读到 vendor 和 characters（file:// 读不了 PSD）。"""
    global _server
    if _server:
        return _server.server_address[1]
    class H(http.server.SimpleHTTPRequestHandler):
        # 引擎只允许读它自己目录下的相对路径，所以把 /vendor/Anime2.5DRig/characters/ 映射到项目的 characters/
        def translate_path(self, path):
            pre = "/vendor/Anime2.5DRig/characters/"
            if path.startswith(pre):
                path = "/characters/" + path[len(pre):]
            return super().translate_path(path)

        def log_message(self, *a, **k):
            pass
    h = functools.partial(H, directory=str(ROOT))
    _server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), h)
    threading.Thread(target=_server.serve_forever, daemon=True).start()
    return _server.server_address[1]


def url_for(character, port):
    return f"http://127.0.0.1:{port}/{RIG}?obs=1&model=characters/{character}/model.psd&settings=characters/{character}/model.rig.json"


STATES = ("idle", "working", "done", "error")


def js_set_state(state):
    if state not in STATES:
        raise ValueError(f"unknown state: {state}")
    return f"window.cuddleSetState&&window.cuddleSetState('{state}')"


def talk_seconds(text):
    """说话（张嘴）时长：按字数，1.5–8 秒。"""
    return max(1.5, min(8.0, len(text) / 8))


def js_say(text):
    return f"window.cuddleSay&&window.cuddleSay({talk_seconds(text):.1f})"


MAIN_WORLD = 0   # QWebEngineScript.MainWorld：表演层要能碰到引擎自己的变量（NP、deform、auto），不能放在隔离的世界里跑


def js_act(name):
    import json
    return f"window.cuddleAct&&window.cuddleAct({json.dumps(str(name))})"


def js_progress(value, label):
    import json
    return f"window.cuddleProgress&&window.cuddleProgress({float(value)},{json.dumps(label)})"


def fit_of(character):
    """读 characters/<角色>/display.json：{"scale": 放大倍数, "feet_y": 脚底在画面里的高度(0 顶–1 底), "shift_y": 往下挪多少(画面高的比例),
    "arm_l"/"arm_r": 左右肩膀点, "mid_x": 身体中线}。
    没有这个文件或读不了就原样显示。"""
    import json
    f = ROOT / "characters" / str(character) / "display.json"
    try:
        d = json.loads(f.read_text(encoding="utf-8"))
        out = {k: float(d[k]) for k in ("scale", "feet_y", "shift_y", "mid_x", "arm_l_rest", "arm_r_rest") if k in d}
        if d.get("hands_over_body"):                     # 手臂画在衣服前面（手臂垂在裙子两边的角色，如重画后的鲸鱼娘）
            out["hands_over_body"] = True
        for k in ("arm_l", "arm_r"):                     # 肩膀点（PSD 像素坐标），由 _tools/arm_pivots.py 算好写入
            if k in d:
                out[k] = [float(d[k][0]), float(d[k][1])]
        return out
    except (OSError, ValueError, TypeError, IndexError, KeyError):
        return {}


def js_fit(fit, character=""):
    """装好表演层后告诉它：这个角色的显示大小，和它是谁（有的角色有自己的招牌动作，见 perf.js 的 SIGNATURE）。"""
    import json
    return f"window.cuddleChar={json.dumps(str(character))};window.cuddleFit&&window.cuddleFit({json.dumps(fit)})"


def hide_editor_js():
    """引擎网页一开始会先画出整套日文编辑界面，等它自己的脚本给 body 加上 obs 类才切成只显示角色。
    在网页刚建立时塞一段样式：body 没有 obs 类时整页隐藏，这样启动和换角色时都不会闪编辑界面（不改 vendor）。"""
    return ("(function(){var css='body:not(.obs){visibility:hidden!important;background:transparent!important}';"
            "function add(){if(document.getElementById('cuddle-hide-editor'))return true;"
            "var r=document.head||document.documentElement;if(!r)return false;"
            "var s=document.createElement('style');s.id='cuddle-hide-editor';s.textContent=css;r.appendChild(s);return true;}"
            "if(!add()){var o=new MutationObserver(function(){if(add())o.disconnect();});"
            "o.observe(document,{childList:true,subtree:true});}})();")


def create_view(character="c_niang"):
    """返回一个透明背景的网页组件，并订阅换角色消息。"""
    from PySide6.QtCore import QUrl, Qt
    from PySide6.QtWebEngineWidgets import QWebEngineView
    port = start_server()
    view = QWebEngineView()
    view.setAttribute(Qt.WA_TranslucentBackground)
    view.page().setBackgroundColor(Qt.transparent)
    view.setAcceptDrops(False)          # 拖进来的图片交给外壳窗口处理，不让网页吃掉
    from PySide6.QtWebEngineCore import QWebEngineScript
    hide = QWebEngineScript()
    hide.setName("cuddle-hide-editor")
    hide.setSourceCode(hide_editor_js())
    hide.setInjectionPoint(QWebEngineScript.DocumentCreation)
    hide.setWorldId(QWebEngineScript.MainWorld)
    hide.setRunsOnSubFrames(False)
    view.page().scripts().insert(hide)  # 每次加载（含换角色）都先藏起编辑界面
    perf = (Path(__file__).with_name("perf.js")).read_text(encoding="utf-8")
    cur = {"name": character}
    view.loadFinished.connect(lambda ok: view.page().runJavaScript(perf + ";\n" + js_fit(fit_of(cur["name"]), cur["name"]), MAIN_WORLD))   # 每次（换角色）加载完都装上表演层和显示大小

    def switch(name):
        cur["name"] = name
        view.load(QUrl(url_for(name, port)))
    view.load(QUrl(url_for(character, port)))
    bus.subscribe("avatar.set_character", switch)
    bus.subscribe("avatar.set_state", lambda state: view.page().runJavaScript(js_set_state(state), MAIN_WORLD))
    bus.subscribe("avatar.say", lambda text: view.page().runJavaScript(js_say(text), MAIN_WORLD))
    bus.subscribe("avatar.progress", lambda value, label: view.page().runJavaScript(js_progress(value, label), MAIN_WORLD))
    bus.subscribe("avatar.act", lambda name: view.page().runJavaScript(js_act(name), MAIN_WORLD))
    for ev in ("brain.ask", "ui.open_chat", "ui.egg"):           # 有人理它了：叫醒、重新算“很久没人理”
        bus.subscribe(ev, lambda **_: view.page().runJavaScript("window.cuddleWake&&window.cuddleWake()", MAIN_WORLD))
    return view


# 导入形象（2026-12-12）：对外只有这两个口子，实现在 skin_import.py（psd-tools 只在真导入时才加载）
from cuddlepuff.avatar.skin_import import SkinImportError, import_skin, list_characters  # noqa: E402,F401
