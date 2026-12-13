"""角色显示大小（characters/<角色>/display.json）：鲸鱼娘在 PSD 里画得小，显示时放大对齐。"""
from cuddlepuff import avatar


def test_whale_has_fit_and_others_dont():
    w = avatar.fit_of("whale_niang")
    assert w["scale"] > 1.2 and 0 < w["feet_y"] <= 1
    for c in ("c_niang", "bao_mei", "g_mummy"):
        f = avatar.fit_of(c)
        assert "scale" not in f                      # 只有鲸鱼娘放大
        assert len(f["arm_l"]) == 2 and f["arm_l"][0] < f["mid_x"] < f["arm_r"][0]   # 肩膀点在中线两边
    assert avatar.fit_of("no_such_character") == {}


def test_js_fit_is_safe_call():
    js = avatar.js_fit({"scale": 1.32})
    assert "window.cuddleFit&&window.cuddleFit(" in js and "1.32" in js
    assert avatar.js_fit({}, "g_mummy").startswith('window.cuddleChar="g_mummy";')
