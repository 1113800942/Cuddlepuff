"""消息清单（契约）。所有模块只按这里的事件名和字段收发消息。"""
import json
from pathlib import Path

EVENTS = json.loads((Path(__file__).with_name("events.json")).read_text(encoding="utf-8"))


def check(name, payload):
    """事件名必须在清单里，字段必须一个不多一个不少。"""
    if name not in EVENTS:
        raise KeyError(f"unknown event: {name}")
    want = set(EVENTS[name]["fields"])
    got = set(payload)
    if want != got:
        raise ValueError(f"{name} fields wrong: want {sorted(want)}, got {sorted(got)}")
