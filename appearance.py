"""Persistent appearance choice. Default is readable daylight on first use."""
import json
import threading
import time
from pathlib import Path

THEMES={'light':'Sáng rõ','warm':'Sáng dịu','dark':'Đêm','contrast':'Tương phản cao'}
class Appearance:
    def __init__(self,path):
        self.path=Path(path);self.lock=threading.Lock();self.theme='light';self.stamp=None;self.last_checked=-float('inf')
        self.reload()
    def reload(self):
        with self.lock:
            now=time.monotonic()
            if now-self.last_checked<.5:return self.theme
            self.last_checked=now
            stamp=self.path.stat().st_mtime_ns if self.path.exists() else None
            if stamp==self.stamp:return self.theme
            try:
                value=json.loads(self.path.read_text(encoding='utf-8')) if stamp else {}
                name=value.get('theme','light')
                if name in THEMES:self.theme=name
            except (ValueError,OSError,AttributeError):pass
            self.stamp=stamp;return self.theme
    def save(self,name):
        if name not in THEMES:raise ValueError('Theme không hợp lệ')
        with self.lock:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            temp=self.path.with_suffix('.tmp');temp.write_text(json.dumps({'theme':name}),encoding='utf-8');temp.replace(self.path)
            self.theme=name;self.stamp=self.path.stat().st_mtime_ns
