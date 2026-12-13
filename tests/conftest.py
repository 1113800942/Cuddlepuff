import pytest


@pytest.fixture(autouse=True)
def _chinese_ui():
    """测试里断言的文字按中文写；每个测试开始前把界面语言设回中文，免得被别的测试改掉。"""
    from cuddlepuff import i18n
    i18n.set_language("zh")
    yield


@pytest.fixture(autouse=True)
def _private_appdata(tmp_path_factory, monkeypatch):
    """测试不许写到真的 %APPDATA%\\Cuddlepuff（2026-12-11：测试的朗读记录混进了用户的 speech.log）。"""
    monkeypatch.setenv("APPDATA", str(tmp_path_factory.mktemp("appdata")))
    yield


@pytest.fixture(autouse=True)
def _no_real_connector_install(monkeypatch):
    """测试里不许真去后台装连接小程序（会下载 Node 和 npm 包）：换成只记一笔。"""
    from cuddlepuff.settings import profiles
    calls = []
    monkeypatch.setattr(profiles, "install_connector_later", calls.append)
    yield calls
