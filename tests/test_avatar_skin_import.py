"""导入形象（avatar.skin_import）：用假的 See-through PSD 测，不碰真的 characters/。"""
import json, zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image
from psd_tools import PSDImage
from psd_tools.api.layers import PixelLayer

from cuddlepuff import avatar
from cuddlepuff.avatar import skin_import as S

ROOT = Path(__file__).resolve().parents[1]


def _blob(w, h, color):
    a = np.zeros((h, w, 4), np.uint8); a[..., :3] = color; a[..., 3] = 255
    return Image.fromarray(a, "RGBA")


def _fake_psd(path, names=("back hair", "handwear", "topwear", "bottomwear", "face", "eyewhite", "irides-l", "irides-r",
                           "eyelash", "eyebrow", "mouth", "front hair", "headwear")):
    """512×512 的假形象：每层一个色块，放在大致对的位置；irides 拆成左右两层，看会不会合成一层。"""
    psd = PSDImage.new("RGBA", (512, 512))
    boxes = {"back hair": (140, 60, 230, 260), "handwear": (120, 250, 270, 60), "topwear": (200, 240, 110, 120),
             "bottomwear": (190, 350, 130, 110), "face": (190, 90, 130, 140), "eyewhite": (210, 150, 90, 30),
             "irides-l": (215, 152, 25, 25), "irides-r": (270, 152, 25, 25), "eyelash": (205, 140, 100, 15),
             "eyebrow": (210, 125, 90, 10), "mouth": (240, 200, 30, 10), "front hair": (180, 70, 150, 90), "headwear": (300, 70, 40, 40)}
    for i, n in enumerate(names):
        x, y, w, h = boxes[n]
        psd.append(PixelLayer.frompil(_blob(w, h, (i * 17 % 255, 120, 200)), psd, n, y, x))
    psd.save(path)
    return path


@pytest.fixture
def chars(tmp_path, monkeypatch):
    d = tmp_path / "characters"; d.mkdir()
    monkeypatch.setattr(S, "CHARS", d)                    # 模板仍用项目里 c_niang 的
    return d


def test_import_psd_makes_a_full_skin(tmp_path, chars):
    cid = S.import_skin(_fake_psd(tmp_path / "My Girl.psd"))
    d = chars / cid
    assert cid.startswith("u_My_Girl_")
    assert all((d / f).is_file() for f in ("model.psd", "model.rig.json", "icon.png", "display.json", "meta.json"))
    names = [l.name for l in PSDImage.open(d / "model.psd")]
    assert "irides" in names and "irides-l" not in names          # 左右两层合成一层，眨眼才认得
    assert names[-1] == "headwear"                                # 发饰放最上面
    rig = json.loads((d / "model.rig.json").read_text(encoding="utf-8"))
    assert [x["id"].split(":", 1)[1] for x in rig["layers"]] == names
    assert Image.open(d / "icon.png").size == (256, 256)
    disp = json.loads((d / "display.json").read_text(encoding="utf-8"))
    assert {"mid_x", "arm_l", "arm_r"} <= set(disp)
    assert json.loads((d / "meta.json").read_text(encoding="utf-8"))["name"] == "My Girl"
    assert not [p for p in chars.iterdir() if p.name != cid]      # 临时文件夹收拾干净了


def test_zip_picks_the_character_not_the_depth(tmp_path, chars):
    _fake_psd(tmp_path / "a.psd")
    _fake_psd(tmp_path / "a_depth.psd", names=("face",))           # 深度图那个缺层，选错就会报错
    z = tmp_path / "pack.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.write(tmp_path / "a_depth.psd", "seethrough_00001_depth.psd")
        zf.write(tmp_path / "a.psd", "seethrough_00001.psd")
    cid = S.import_skin(z)
    assert (chars / cid / "model.psd").is_file()


def test_missing_core_layers_is_refused(tmp_path, chars):
    with pytest.raises(S.SkinImportError) as e:
        S.import_skin(_fake_psd(tmp_path / "x.psd", names=("back hair", "topwear", "face")))
    assert e.value.key == "skin.err_layers" and "front hair" in e.value.kw["layers"]
    assert not list(chars.iterdir())                               # 失败不留半个角色


@pytest.mark.parametrize("name,key", [("x.png", "skin.err_type"), ("x.zip", "skin.err_type")])
def test_wrong_files(tmp_path, chars, name, key):
    (tmp_path / name).write_bytes(b"not really")
    with pytest.raises(S.SkinImportError) as e:
        S.import_skin(tmp_path / name)
    assert e.value.key == key


def test_zip_without_psd(tmp_path, chars):
    z = tmp_path / "e.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("readme.txt", "hi")
    with pytest.raises(S.SkinImportError) as e:
        S.import_skin(z)
    assert e.value.key == "skin.err_no_psd"


def test_list_characters_builtin_first_then_imported(tmp_path, chars):
    cid = S.import_skin(_fake_psd(tmp_path / "Neko.psd"))
    (chars / "half_done").mkdir()                                  # 缺文件的文件夹不列
    got = avatar.list_characters([("char.c_niang", "c_niang")])
    assert got == [("char.c_niang", "c_niang"), ("Neko", cid)]


def test_error_keys_exist_in_all_locales():
    import re
    keys = set(re.findall(r'"(skin\.[a-z_]+)"', (ROOT / "cuddlepuff" / "avatar" / "skin_import.py").read_text(encoding="utf-8")))
    keys |= {"skin.import", "skin.pick_title", "skin.importing", "skin.done", "skin.err_other"}
    for p in (ROOT / "cuddlepuff" / "i18n" / "locales").glob("*.json"):
        assert not keys - set(json.loads(p.read_text(encoding="utf-8"))), p.name
