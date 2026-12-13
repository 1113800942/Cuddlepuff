import urllib.request
from cuddlepuff import avatar


def test_url_points_at_character():
    u = avatar.url_for("bao_mei", 1234)
    assert "model=characters/bao_mei/model.psd" in u and "settings=characters/bao_mei/model.rig.json" in u


def test_server_serves_rig():
    port = avatar.start_server()
    with urllib.request.urlopen(f"http://127.0.0.1:{port}/{avatar.RIG}") as r:
        assert r.status == 200


def test_server_serves_character_under_rig_path():
    port = avatar.start_server()
    u = f"http://127.0.0.1:{port}/vendor/Anime2.5DRig/characters/c_niang/model.psd"
    with urllib.request.urlopen(u) as r:
        assert r.status == 200


def test_state_js_and_unknown_state():
    import pytest
    assert "working" in avatar.js_set_state("working")
    with pytest.raises(ValueError):
        avatar.js_set_state("dance")


def test_perf_js_exists():
    from pathlib import Path
    js = (Path(avatar.__file__).with_name("perf.js")).read_text(encoding="utf-8")
    assert "cuddleSetState" in js and "anime25d-camera" in js


def test_hide_editor_js_hides_until_obs_mode():
    js = avatar.hide_editor_js()
    assert "body:not(.obs){visibility:hidden" in js and "MutationObserver" in js
