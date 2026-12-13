"""给角色算肩膀点（手臂绕着转的点）和手臂静止时的抬起角，写进 characters/<角色>/display.json 的 arm_l / arm_r / mid_x / arm_l_rest / arm_r_rest。
用法：python _tools/arm_pivots.py <角色> [...]（开发时跑一次；桌宠运行时不需要 psd-tools）
算法：手那一层（handwear）的不透明像素按身体中线分左右两半；每一半取最上面 15% 高度里、靠中线那一半像素的平均位置当肩膀。"""
import sys, json
from pathlib import Path
import numpy as np
from psd_tools import PSDImage

ROOT = Path(__file__).resolve().parents[1]


def pivots(character):
    psd = PSDImage.open(ROOT / "characters" / character / "model.psd")
    layers = {l.name: l for l in psd.descendants() if not l.is_group()}
    hw = layers.get("handwear")
    if hw is None:
        return None
    body = [layers[n] for n in ("topwear", "bottomwear", "legwear") if n in layers]
    mid = (np.mean([(l.left + l.right) / 2 for l in body]) if body else (hw.left + hw.right) / 2)
    a = np.array(hw.topil().convert("RGBA"))[:, :, 3] > 40
    ys, xs = np.nonzero(a)
    xs = xs + hw.left; ys = ys + hw.top
    out = {"mid_x": round(float(mid), 1)}
    for side, sel in (("arm_l", xs < mid), ("arm_r", xs >= mid)):
        if sel.sum() < 50:
            return None
        sx, sy = xs[sel], ys[sel]
        top = sy <= sy.min() + 0.15 * (sy.max() - sy.min())
        tx, ty = sx[top], sy[top]
        inner = (tx >= np.median(tx)) if side == "arm_l" else (tx <= np.median(tx))
        px, py = float(tx[inner].mean()), float(ty[inner].mean())
        out[side] = [round(px, 1), round(py, 1)]
        d = np.hypot(sx - px, sy - py); far = d >= np.percentile(d, 70)          # 离肩膀最远的那 30%＝手
        hx, hy = float(sx[far].mean()) - px, float(sy[far].mean()) - py
        ang = float(np.arctan2(hy, hx))                                         # 屏幕坐标（y 向下）里手臂的方向
        # 换成“抬起角”：0＝垂直向下，π/2＝水平向外，π＝举过头顶；负数＝往身体里收
        out[side + "_rest"] = round(ang - np.pi / 2 if side == "arm_l" else np.pi / 2 - ang, 3)
    return out


if __name__ == "__main__":
    for c in sys.argv[1:]:
        p = pivots(c)
        f = ROOT / "characters" / c / "display.json"
        d = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
        if p:
            d.update(p)
            f.write_text(json.dumps(d, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(c, p)
