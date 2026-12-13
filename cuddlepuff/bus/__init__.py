"""消息总线：模块之间只经这里说话，不直接互相调用。"""
from collections import defaultdict
from cuddlepuff import contracts

_subs = defaultdict(list)


def subscribe(name, handler):
    if name not in contracts.EVENTS:
        raise KeyError(f"unknown event: {name}")
    _subs[name].append(handler)


def publish(event, /, **payload):   # event 只能按位置传，消息字段里可以有 name
    contracts.check(event, payload)
    for h in list(_subs[event]):
        h(**payload)


def reset():
    """测试用：清空所有订阅。"""
    _subs.clear()
