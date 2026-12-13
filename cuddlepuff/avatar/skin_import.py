"""导入形象（2026-12-12 用户定）：用户选一个 See-through 拆好的 PSD，或装着它的 zip（比如 RunningHub 上下载的包：一个形象 PSD + 一个 _depth.psd），
桌宠自动做我们原来手工做的几步，装成 characters/<编号>/ 下的一个角色：
  1. 整理图层（照 _work/avatar_fix/build_psd.py）：左右分开的层（xxx-l / xxx-r）合成一层；alpha<16 的噪点清零；去掉离实心像素太远的雾边；
     几乎全空的杂层丢掉，核心层再小也留；发饰 / 帽子（headwear）放最上面；
  2. 动作参数 model.rig.json：照 c_niang 的模板，每层的深度按图层名取（照 install_char.py）；
  3. 头像 icon.png：从拼好的图里裁头部（脸 + 头发的范围），256×256；
  4. 显示参数 display.json：肩膀点和手臂静止角（照 _tools/arm_pivots.py，那边也改成调这里）；
  5. meta.json：显示名（文件名）、来源、导入时间。
固定接口（avatar 模块对外只有这两个，其他模块不 import 这里）：
  list_characters(builtin) -> [(菜单文字的键或名字, 角色编号)]      import_skin(路径) -> 角色编号（失败抛 SkinImportError，带语言文件的键）
只写 characters/<新编号>/（先写到临时文件夹，全部成功才改名），不碰已有角色。"""
import json, re, shutil, tempfile, time, zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CHARS = ROOT / "characters"
TEMPLATE = CHARS / "c_niang" / "model.rig.json"
CORE = ("face", "front hair", "back hair", "eyewhite", "irides", "eyelash", "eyebrow", "mouth")
MUST = ("face", "front hair", "eyewhite", "irides")      # 缺了这几层就不能眨眼 / 看不出脸，直接不收
SKIN_FILES = ("model.psd", "model.rig.json", "icon.png")


class SkinImportError(Exception):
    """key：语言文件里的提示键；kw：填进提示的值。"""
    def __init__(self, key, **kw):
        super().__init__(key)
        self.key, self.kw = key, kw


def list_characters(builtin):
    """菜单用的角色清单：先是自带的（按 builtin 的顺序，文字是语言文件的键），再是导入的（文字就是它的名字）。"""
    out = list(builtin)
    known = {n for _, n in builtin}
    for d in sorted(CHARS.iterdir()) if CHARS.is_dir() else []:
        if d.name in known or not all((d / f).is_file() for f in SKIN_FILES):
            continue
        try:
            name = json.loads((d / "meta.json").read_text(encoding="utf-8")).get("name") or d.name
        except (OSError, ValueError):
            name = d.name
        out.append((name, d.name))
    return out


def _pick_psd(src, tmp):
    """返回要导入的 PSD 路径：直接给的 .psd，或 zip 里最大的那个不是 _depth 的 .psd。"""
    src = Path(src)
    if src.suffix.lower() == ".psd":
        return src
    if src.suffix.lower() != ".zip":
        raise SkinImportError("skin.err_type")
    try:
        with zipfile.ZipFile(src) as z:
            cands = [i for i in z.infolist() if i.filename.lower().endswith(".psd")
                     and not Path(i.filename).stem.lower().endswith("_depth") and not i.is_dir()]
            if not cands:
                raise SkinImportError("skin.err_no_psd")
            best = max(cands, key=lambda i: i.file_size)
            out = Path(tmp) / "src.psd"
            with z.open(best) as f, open(out, "wb") as g:
                shutil.copyfileobj(f, g)
            return out
    except zipfile.BadZipFile:
        raise SkinImportError("skin.err_type")


def _layers(psd_path):
    """按 build_psd.py 的规则整理图层：返回 (宽, 高, [(名字, RGBA 整画布 numpy)] 从下到上)。"""
    import numpy as np
    from PIL import Image, ImageFilter
    from psd_tools import PSDImage
    try:
        psd = PSDImage.open(psd_path)
    except Exception:
        raise SkinImportError("skin.err_bad_psd")
    W, H = psd.width, psd.height
    groups, order = {}, []
    for L in psd.descendants():
        if L.is_group():
            continue
        im = L.topil()
        if im is None:
            continue
        a = np.array(im.convert("RGBA"))
        a[..., 3] = np.where(a[..., 3] < 16, 0, a[..., 3])
        canvas = np.zeros((H, W, 4), np.uint8)
        x0, y0 = max(L.left, 0), max(L.top, 0)
        sx, sy = x0 - L.left, y0 - L.top
        w, h = min(a.shape[1] - sx, W - x0), min(a.shape[0] - sy, H - y0)
        if w <= 0 or h <= 0:
            continue
        canvas[y0:y0 + h, x0:x0 + w] = a[sy:sy + h, sx:sx + w]
        base = re.sub(r"[ _-](l|r)$", "", L.name.strip().lower())
        if base not in groups:
            groups[base] = np.zeros((H, W, 4), np.uint8); order.append(base)
        m = canvas[..., 3] > groups[base][..., 3]
        groups[base][m] = canvas[m]
    for px in groups.values():                     # 雾边：离实心像素（alpha>200）超过 4 像素的半透明像素清掉
        al = px[..., 3]
        near = np.array(Image.fromarray(((al > 200) * 255).astype(np.uint8)).filter(ImageFilter.MaxFilter(9))) > 0
        px[(al < 200) & ~near] = 0
    kept = [b for b in order if (groups[b][..., 3] > 128).sum() >= 40 or (b in CORE and groups[b][..., 3].any())]
    missing = [b for b in MUST if b not in kept]
    if missing:
        raise SkinImportError("skin.err_layers", layers=", ".join(missing))
    kept = [b for b in kept if b != "headwear"] + (["headwear"] if "headwear" in kept else [])
    return W, H, [(b, groups[b]) for b in kept]


def _pivots(layers):
    """肩膀点和手臂静止角（_tools/arm_pivots.py 的算法）；没有手那一层就返回 {}。"""
    import numpy as np
    L = dict(layers)
    if "handwear" not in L:
        return {}
    def box(px):
        ys, xs = np.nonzero(px[..., 3]); return xs.min(), xs.max() + 1
    body = [box(L[n]) for n in ("topwear", "bottomwear", "legwear") if n in L]
    hl, hr = box(L["handwear"])
    mid = float(np.mean([(a + b) / 2 for a, b in body])) if body else (hl + hr) / 2
    ys, xs = np.nonzero(L["handwear"][..., 3] > 40)
    out = {"mid_x": round(mid, 1)}
    for side, sel in (("arm_l", xs < mid), ("arm_r", xs >= mid)):
        if sel.sum() < 50:
            return {}
        sx, sy = xs[sel], ys[sel]
        top = sy <= sy.min() + 0.15 * (sy.max() - sy.min())
        tx, ty = sx[top], sy[top]
        inner = (tx >= np.median(tx)) if side == "arm_l" else (tx <= np.median(tx))
        px, py = float(tx[inner].mean()), float(ty[inner].mean())
        out[side] = [round(px, 1), round(py, 1)]
        d = np.hypot(sx - px, sy - py); far = d >= np.percentile(d, 70)
        ang = float(np.arctan2(float(sy[far].mean()) - py, float(sx[far].mean()) - px))
        out[side + "_rest"] = round(ang - np.pi / 2 if side == "arm_l" else np.pi / 2 - ang, 3)
    return out


def _icon(layers, size):
    """头像：所有层拼起来，裁脸 + 前后头发的范围（正方形，略放宽），256×256。"""
    import numpy as np
    from PIL import Image
    W, H = size
    comp = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    for _, px in layers:
        comp.alpha_composite(Image.fromarray(px, "RGBA"))
    ys, xs = np.nonzero(dict(layers)["face"][..., 3] > 40)          # 以脸为中心（长头发很宽，按头发框会裁进半个身子）
    fw, fh = xs.max() - xs.min(), ys.max() - ys.min()
    s = max(fw, fh) * 1.75
    cx, cy = (xs.min() + xs.max()) / 2, (ys.min() + ys.max()) / 2 - 0.1 * s   # 稍微往上，留出头顶的头发
    box = (int(cx - s / 2), int(cy - s / 2), int(cx + s / 2), int(cy + s / 2))
    return comp.crop(box).resize((256, 256), Image.LANCZOS)


def import_skin(src):
    """导入一个形象，返回新角色编号（characters/ 下的文件夹名）。"""
    from PIL import Image
    from psd_tools import PSDImage
    from psd_tools.api.layers import PixelLayer
    import numpy as np
    src = Path(src)
    stem = re.sub(r"[^0-9A-Za-z_-]+", "_", src.stem).strip("_")[:24] or "skin"
    cid = f"u_{stem}_{time.strftime('%Y%m%d%H%M%S')}"
    CHARS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=CHARS) as tmp:
        psd_path = _pick_psd(src, tmp)
        W, H, layers = _layers(psd_path)
        d = Path(tmp) / "skin"; d.mkdir()
        psd = PSDImage.new("RGBA", (W, H))
        for name, px in layers:
            ys, xs = np.nonzero(px[..., 3])
            t, l, b, r = ys.min(), xs.min(), ys.max() + 1, xs.max() + 1
            psd.append(PixelLayer.frompil(Image.fromarray(px[t:b, l:r], "RGBA"), psd, name, int(t), int(l)))
        psd.save(d / "model.psd")
        tpl = json.loads(TEMPLATE.read_text(encoding="utf-8"))
        depth = {x["id"].split(":", 1)[1]: x["depth"] for x in tpl["layers"]}
        tpl.update(modelName="model.psd", modelId=f"cuddlepuff-{cid}", anchors={},
                   layers=[{"id": f"{i}:{n}", "visible": True, "opacity": 1, "depth": depth.get(n, 1.0)} for i, (n, _) in enumerate(layers)])
        (d / "model.rig.json").write_text(json.dumps(tpl, ensure_ascii=False, indent=2), encoding="utf-8")
        _icon(layers, (W, H)).save(d / "icon.png")
        (d / "display.json").write_text(json.dumps(_pivots(layers), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (d / "meta.json").write_text(json.dumps({"name": src.stem[:40], "source": src.name, "imported": time.strftime("%Y-%m-%d %H:%M")},
                                                ensure_ascii=False, indent=2), encoding="utf-8")
        d.rename(CHARS / cid)
    return cid
