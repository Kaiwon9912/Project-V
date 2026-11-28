"""Local interaction policy: no extra model calls for idle checks."""
import json
import threading
import time
from pathlib import Path


class InteractionSettings:
    DEFAULTS = dict(proactive=False, idle_seconds=120, cooldown_seconds=600,
                    quiet_start=22, quiet_end=8)

    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.value = dict(self.DEFAULTS)
        if self.path.exists():
            self.value = self.validate(dict(self.value, **json.loads(self.path.read_text(encoding='utf-8'))))

    @classmethod
    def validate(cls, data):
        value = {key: data.get(key, default) for key, default in cls.DEFAULTS.items()}
        for key in ('proactive',):
            if not isinstance(value[key], bool):
                raise ValueError('Cần giá trị bật/tắt')
        for key, low, high in [('idle_seconds',30,3600), ('cooldown_seconds',60,86400),
                               ('quiet_start',0,23), ('quiet_end',0,23)]:
            number = float(value[key])
            if not number.is_integer() or not low <= number <= high:
                raise ValueError(f'{key}: số nguyên từ {low} đến {high}')
            value[key] = int(number)
        return value

    def snapshot(self):
        with self.lock:
            return dict(self.value)

    def save(self, data):
        value = self.validate(data)
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temp = self.path.with_suffix('.tmp')
            temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
            temp.replace(self.path)
            self.value = value


class InteractionPolicy:
    def __init__(self):
        self.last_activity = time.monotonic()
        self.last_nudge = float('-inf')
        self.awaiting_reply = False
        self.has_conversation = False

    def activity(self, user=False):
        self.last_activity = time.monotonic()
        if user:
            self.awaiting_reply = False
            self.has_conversation = True

    def should_nudge(self, settings, hour, busy=False, now=None):
        now = time.monotonic() if now is None else now
        start, end = settings['quiet_start'], settings['quiet_end']
        quiet = (start <= hour < end) if start < end else (hour >= start or hour < end) if start != end else False
        return (settings['proactive'] and not quiet and not busy
                and self.has_conversation and not self.awaiting_reply
                and now-self.last_activity >= settings['idle_seconds']
                and now-self.last_nudge >= settings['cooldown_seconds'])

    def nudged(self):
        self.last_nudge = time.monotonic()
        self.awaiting_reply = True


PROACTIVE_PROMPT = ('Người dùng đang im lặng. Nếu câu chuyện trước có việc còn dang dở, '
                    'hỏi tiếp đúng một câu ngắn, nhẹ nhàng; nếu không, hỏi họ có muốn tiếp tục không. '
                    'Không tự trả lời thay người dùng, không bịa sự kiện, không nhắc rằng họ đã nói câu này.')
