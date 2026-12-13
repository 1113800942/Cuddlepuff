"""对话窗口、设置窗口记住位置和大小，打开时挪进屏幕里（2026-12-12 用户定）。"""
from cuddlepuff import theme
from cuddlepuff.chat import load_ui, save_ui

SCREEN = [(0, 0, 1920, 1040)]                       # 1080p 去掉任务栏


def test_fit_rect_keeps_inside_screen():
    assert theme.fit_rect((100, 100, 540, 660), SCREEN) == (100, 100, 540, 660)       # 本来就在屏幕里：不动
    assert theme.fit_rect((1600, 700, 900, 650), SCREEN) == (1020, 390, 900, 650)     # 一半在外面：挪回来
    assert theme.fit_rect((-500, -300, 900, 650), SCREEN) == (0, 0, 900, 650)
    assert theme.fit_rect((0, 0, 2500, 1400), SCREEN) == (0, 0, 1920, 1040)           # 比屏幕大：缩到屏幕大小
    assert theme.fit_rect((10, 0, 540, 660), SCREEN, top_margin=32)[1] == 32          # 标题栏留出来


def test_fit_rect_picks_the_screen_it_is_on():
    two = [(0, 0, 1920, 1040), (1920, 0, 2560, 1400)]
    assert theme.fit_rect((2000, 100, 800, 600), two) == (2000, 100, 800, 600)        # 在第二块屏上：留在那
    assert theme.fit_rect((9000, 9000, 800, 600), two) == (1120, 440, 800, 600)       # 哪块都不挨（屏幕拔了）：回第一块


def test_chat_ui_remembers_geom(tmp_path):
    assert load_ui(tmp_path)["geom"] is None
    ui = load_ui(tmp_path); ui["geom"] = [10, 20, 700, 800]; save_ui(tmp_path, ui)
    assert load_ui(tmp_path) == {"zoom": 1.0, "muted": False, "geom": [10, 20, 700, 800]}
    (tmp_path / "chat_ui.json").write_text('{"geom": "bad"}', encoding="utf-8")
    assert load_ui(tmp_path)["geom"] is None


def test_settings_window_remembers_geom(tmp_path, monkeypatch):
    monkeypatch.setenv("APPDATA", str(tmp_path))
    from cuddlepuff import settings as S
    assert S.window_geom() is None
    S.save_window_geom([30, 40, 900, 650])
    assert S.window_geom() == [30, 40, 900, 650]
    assert not (tmp_path / "Cuddlepuff" / "settings.json").exists()   # 不碰设置本身
