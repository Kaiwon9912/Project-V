"""Local time settings and deterministic Vietnamese date windows (UTC storage)."""
import json
import re
import threading
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path

VN=timezone(timedelta(hours=7), 'Asia/Ho_Chi_Minh')

def tz_for(name):
    if name in ('Asia/Ho_Chi_Minh','Asia/Saigon'):return VN
    if name=='UTC':return timezone.utc
    if name=='Máy tính':return datetime.now().astimezone().tzinfo
    raise ValueError('Chọn múi giờ Việt Nam, UTC hoặc Máy tính')

class ContextSettings:
    def __init__(self,path):
        self.path=Path(path);self.lock=threading.Lock()
        self.value=dict(timezone='Asia/Ho_Chi_Minh',max_chars=6000,recent_count=6,recent_chars=2400,temporal_limit=30,delete_amount=1,delete_unit='hours',delete_mode='recent')
        if self.path.exists():self.value=self.validate(dict(self.value,**json.loads(self.path.read_text(encoding='utf-8'))))
    def snapshot(self):
        with self.lock:return dict(self.value)
    @staticmethod
    def validate(data):
        value=dict(data);tz_for(value['timezone'])
        for key,low,high in [('max_chars',1000,32000),('recent_count',0,24),('recent_chars',0,16000),('temporal_limit',1,100),('delete_amount',1,87600)]:
            number=float(value[key])
            if not number.is_integer() or not low<=number<=high:raise ValueError(f'{key}: cần số nguyên từ {low} đến {high}')
            value[key]=int(number)
        if value['delete_unit'] not in ('hours','days') or value['delete_mode'] not in ('recent','older','all'):raise ValueError('Kiểu xóa không hợp lệ')
        return value
    def save(self,data):
        value=self.validate(data)
        with self.lock:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            temp=self.path.with_suffix('.tmp');temp.write_text(json.dumps(value,ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(self.path);self.value=value

def utc_sql(dt):return dt.astimezone(timezone.utc).strftime('%Y-%m-%d %H:%M:%S')
def local_stamp(value,tz):return datetime.fromisoformat(value).replace(tzinfo=timezone.utc).astimezone(tz).strftime('%Y-%m-%d %H:%M:%S %z')

def date_window(query,now):
    """Returns (start,end,label) in local time, half-open. Invalid dates raise ValueError."""
    text=''.join(c for c in unicodedata.normalize('NFD',query.lower().replace('đ','d')) if unicodedata.category(c)!='Mn')
    day=now.replace(hour=0,minute=0,second=0,microsecond=0)
    start=None;end=None
    # Explicit dates take priority over relative month/day wording.
    full=re.search(r'\b(\d{4})-(\d{1,2})-(\d{1,2})\b',text)
    numeric=re.search(r'\b(\d{1,2})[/-](\d{1,2})(?:[/-](\d{4}))?\b',text)
    words=re.search(r'ngay\s+(\d{1,2})\s+thang\s+(truoc|nay|\d{1,2})(?:\s+nam\s+(\d{4}))?',text)
    if full:start=day.replace(year=int(full[1]),month=int(full[2]),day=int(full[3]))
    elif numeric:start=day.replace(year=int(numeric[3] or now.year),month=int(numeric[2]),day=int(numeric[1]))
    elif words:
        year=int(words[3] or now.year);month=now.month
        if words[2]=='truoc':
            month-=1
            if month==0:month=12;year-=1
        elif words[2]!='nay':month=int(words[2])
        start=day.replace(year=year,month=month,day=int(words[1]))
    elif 'hom qua' in text:start=day-timedelta(days=1)
    elif 'hom kia' in text:start=day-timedelta(days=2)
    elif 'hom nay' in text:start=day
    elif match:=re.search(r'\b(\d+)\s+ngay truoc',text):start=day-timedelta(days=int(match[1]))
    elif match:=re.search(r'\b(\d+)\s+(gio|ngay) (gan day|vua qua)',text):
        delta=timedelta(hours=int(match[1])) if match[2]=='gio' else timedelta(days=int(match[1]))
        start=now-delta;end=now
    elif 'thang truoc' in text:
        end=day.replace(day=1);start=(end-timedelta(days=1)).replace(day=1)
    elif 'thang nay' in text:start=day.replace(day=1);end=(start.replace(day=28)+timedelta(days=4)).replace(day=1)
    if start is None:return None
    end=end or start+timedelta(days=1)
    clock=re.search(r'(?:luc|khoang)\s+(\d{1,2})(?::(\d{2})|\s*gio(?:\s+(\d{1,2})\s*phut)?)',text)
    if clock:
        minute=clock[2] or clock[3]
        start=start.replace(hour=int(clock[1]),minute=int(minute or 0));end=start+(timedelta(minutes=1) if minute else timedelta(hours=1))
    return start,end,f'{start:%Y-%m-%d %H:%M} → {end:%Y-%m-%d %H:%M %z} (đầu bao gồm, cuối không bao gồm)'

def deletion_window(settings,now=None):
    now=now or datetime.now(tz_for(settings['timezone']))
    amount=settings['delete_amount']
    delta=timedelta(hours=amount) if settings['delete_unit']=='hours' else timedelta(days=amount)
    cutoff=now-delta
    if settings['delete_mode']=='all':return None,None,'Toàn bộ lịch sử hội thoại'
    if settings['delete_mode']=='older':return None,utc_sql(cutoff),f'Lịch sử cũ hơn {cutoff:%Y-%m-%d %H:%M:%S %z}'
    return utc_sql(cutoff),utc_sql(now),f'Lịch sử trong khoảng {cutoff:%Y-%m-%d %H:%M:%S} đến {now:%Y-%m-%d %H:%M:%S %z}'
