import pytest
from cuddlepuff import bus


def setup_function():
    bus.reset()


def test_publish_reaches_subscriber():
    got = []
    bus.subscribe("avatar.set_state", lambda state: got.append(state))
    bus.publish("avatar.set_state", state="working")
    assert got == ["working"]


def test_unknown_event_rejected():
    with pytest.raises(KeyError):
        bus.publish("nope", x=1)


def test_wrong_fields_rejected():
    with pytest.raises(ValueError):
        bus.publish("avatar.say", words="hi")


def test_field_called_name_works():
    got = []
    bus.subscribe("avatar.set_character", lambda name: got.append(name))
    bus.publish("avatar.set_character", name="bao_mei")
    assert got == ["bao_mei"]
