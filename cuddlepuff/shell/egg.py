"""shell 的一部分：视频彩蛋什么时候放（只管“放不放”，不管怎么放）。
- 连点桌宠三下：直接放。
- ComfyUI 跑完一张图：两个条件都满足才放——离上次“自己放”至少 15 分钟，再碰运气（大约六次里一次）。
  一晚上连着出图也不会张张都跳（用户 2026-12-11 定：按 10–15 分钟的时间间隔，加上几个条件一起管）。
- 很久没理它（默认 30 分钟）：放一次；之后要等你再理过它，才会再算下一次。"""
import random, time

AUTO_GAP = 15 * 60       # 两次“自己放”之间至少隔 15 分钟（不管跑了多少张图）
DONE_CHANCE = 0.15       # 跑完图时放的机会
IDLE_AFTER = 30 * 60     # 多久没理它算“很久”


class EggPolicy:
    def __init__(self, now=time.time, rnd=random.random):
        self.now, self.rnd = now, rnd
        self.last_auto = -AUTO_GAP
        self.last_touch = now()
        self.idle_played = False

    def touched(self):
        """用户理它了（说话、打开对话、点它）：重新开始算“很久没理”。"""
        self.last_touch = self.now(); self.idle_played = False

    def _auto_ok(self):
        return self.now() - self.last_auto >= AUTO_GAP

    def on_click3(self):
        self.touched()
        return True

    def on_task_done(self):
        if self._auto_ok() and self.rnd() < DONE_CHANCE:
            self.last_auto = self.now(); return True
        return False

    def on_tick(self):
        """每分钟问一次：是不是“很久没理它”该放了。"""
        if not self.idle_played and self.now() - self.last_touch >= IDLE_AFTER and self._auto_ok():
            self.idle_played = True; self.last_auto = self.now(); return True
        return False


def clips_for(folder, character):
    """这个角色的彩蛋片子：video_clips/<角色名>_*.mp4。没有就是空的（这个角色不放彩蛋）。"""
    from pathlib import Path
    d = Path(folder)
    return sorted(str(p) for p in d.glob(f"{character}_*.webp")) if d.is_dir() else []   # 2026-12-12：抠好背景的透明动图


def next_clip(clips, state_file, character):
    """按顺序轮流放（用户 2026-12-11 定：轮流才能保证每次不一样）。放到哪一段记在 state_file 里，重开桌宠接着往下。"""
    import json
    from pathlib import Path
    if not clips:
        return None
    p = Path(state_file)
    try:
        st = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(st, dict):
            st = {}
    except (OSError, ValueError):
        st = {}
    i = st.get(character, -1)
    i = (i + 1) % len(clips) if isinstance(i, int) else 0
    st[character] = i
    try:
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(json.dumps(st), encoding="utf-8")
    except OSError:
        pass
    return clips[i]
