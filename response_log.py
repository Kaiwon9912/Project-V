"""Versioned append-only JSONL telemetry independent of conversation memory."""
from collections import deque
from datetime import datetime, timezone
import functools
import hashlib
import json
from pathlib import Path
import statistics
import math
import threading
import time
import uuid

ROOT=Path(__file__).resolve().parent
LOG_PATH=ROOT/'data/telemetry/responses.jsonl'
LOCAL=threading.local()
LOCK=threading.Lock()
SESSION=uuid.uuid4().hex


def update(**values):
    trace=getattr(LOCAL,'trace',None)
    if trace is not None:trace.update(values)


def audio_started():
    trace=getattr(LOCAL,'trace',None)
    if trace is not None and trace.get('first_audio_ms') is None:
        trace['first_audio_ms']=round((time.perf_counter()-trace['_start'])*1000,2)


def append(record,path=None):
    path=Path(path or LOG_PATH);path.parent.mkdir(parents=True,exist_ok=True)
    data=(json.dumps(record,ensure_ascii=False,allow_nan=False,default=lambda value:value.isoformat() if isinstance(value,datetime) else str(value))+'\n').encode('utf-8')
    with LOCK,path.open('a+b') as output:
        output.seek(0,2)
        if output.tell():
            output.seek(-1,2)
            if output.read(1)!=b'\n':output.write(b'\n')
        output.write(data);output.flush()


def clear(path=None):
    """Delete every logged turn (operator, Memory tab): the log keeps what viewers said and what the AI answered."""
    path=Path(path or LOG_PATH)
    with LOCK:
        if not path.exists():return 0
        size=path.stat().st_size
        with path.open('r+b') as output:output.truncate(0)
    return size


LIVE_KINDS=('tiktok-live',)


def _started_ms(row):
    try:return int(datetime.fromisoformat(row['started_at']).timestamp()*1000)
    except (KeyError,TypeError,ValueError):return None


def live_turns(path=None,kinds=LIVE_KINDS):
    """(started ms, row) of every LIVE turn, oldest first (Memory tab, M11)."""
    path=Path(path or LOG_PATH)
    if not path.exists():return []
    turns=[]
    with LOCK,path.open(encoding='utf-8',errors='replace') as source:
        for line in source:
            try:row=json.loads(line)
            except ValueError:continue
            if isinstance(row,dict) and row.get('kind') in kinds:
                at=_started_ms(row)
                if at is not None:turns.append((at,row))
    return turns


def remove_between(lo_ms,hi_ms,path=None,kinds=LIVE_KINDS):
    """Delete the LIVE turns that started in [lo_ms, hi_ms]; other lines stay as they are."""
    path=Path(path or LOG_PATH)
    if not path.exists():return 0
    removed=0;kept=[]
    with LOCK:
        with path.open('rb') as source:
            for raw in source:
                try:row=json.loads(raw)
                except ValueError:row=None
                at=_started_ms(row) if isinstance(row,dict) and row.get('kind') in kinds else None
                if at is not None and lo_ms<=at<=hi_ms:removed+=1
                else:kept.append(raw if raw.endswith(b'\n') else raw+b'\n')
        if removed:
            temporary=path.with_suffix('.tmp')
            with temporary.open('wb') as output:output.writelines(kept)
            temporary.replace(path)
    return removed


def read(path=None,limit=5000,since=None):
    rows=deque(maxlen=limit);invalid=0;total=0;seen=set()
    path=Path(path or LOG_PATH)
    if not path.exists():return [],0,0
    with LOCK,path.open(encoding='utf-8',errors='replace') as source:
        for line in source:
            try:
                row=json.loads(line)
                if not isinstance(row,dict) or row.get('schema')!=1:raise ValueError()
                if not isinstance(row.get('id'),str) or not isinstance(row.get('started_at'),str):raise ValueError()
                if not isinstance(row.get('total_ms'),(int,float)) or not math.isfinite(row['total_ms']):raise ValueError()
                for key in ('input_chars','output_chars'):
                    if not isinstance(row.get(key),(int,float)) or not math.isfinite(row[key]):raise ValueError()
                for key in ('first_token_ms','speech_wall_ms','prompt_tokens','prompt_eval_ms','eval_ms','load_ms'):
                    if row.get(key) is not None and (not isinstance(row[key],(int,float)) or not math.isfinite(row[key])):raise ValueError()
                if row['id'] in seen:raise ValueError()
                seen.add(row['id'])
                if since and row.get('started_at','')<since:continue
                rows.append(row);total+=1
            except (ValueError,TypeError):invalid+=1
    return list(rows),invalid,total


def revision():
    digest=hashlib.sha256()
    for name in ('main.py','conversation.py','voice_engine.py','avatar_actions.py','response_log.py','tiktok_live.py','comment_simulator.py','gift_interactions.py','live_director.py','live_proactive.py','live_context.py','live_actions.py'):
        path=ROOT/name
        try:
            if path.exists():digest.update(path.read_bytes())
        except OSError:pass
    return digest.hexdigest()[:12]


def logged_response(function):
    @functools.wraps(function)
    def wrapped(client,voice,memory,text,cancel,*args,**kwargs):
        trace=dict(schema=1,id=uuid.uuid4().hex,session=SESSION,revision=revision(),
                   started_at=datetime.now(timezone.utc).isoformat(),input=text,
                   kind='proactive' if kwargs.get('proactive',False) else 'user',
                   input_chars=len(text),output_generated='',output_spoken='',
                   first_token_ms=None,first_audio_ms=None,speech_wall_ms=0.,speech_calls=0,
                   status='completed',_start=time.perf_counter())
        previous=getattr(LOCAL,'trace',None);LOCAL.trace=trace
        try:return function(client,voice,memory,text,cancel,*args,**kwargs)
        except Exception as error:
            trace['status']='error';trace['error']=str(error);raise
        finally:
            trace['total_ms']=round((time.perf_counter()-trace.pop('_start'))*1000,2)
            trace['finished_at']=datetime.now(timezone.utc).isoformat()
            if cancel.is_set() and trace['status']!='error':trace['status']='interrupted'
            trace['output_chars']=len(trace['output_generated'])
            LOCAL.trace=previous
            try:append(trace)
            except (OSError,ValueError,TypeError) as error:
                # Telemetry must never interrupt audio/conversation.
                import logging
                logging.getLogger(__name__).warning('Cannot append response telemetry: %s',error)
    return wrapped


class live_turn:
    """Trace one LIVE director turn like ``logged_response`` (the director path skips respond())."""
    def __init__(self,cancel,**fields):
        self.cancel=cancel
        self.trace=dict(schema=1,id=uuid.uuid4().hex,session=SESSION,revision=revision(),
                        started_at=datetime.now(timezone.utc).isoformat(),input='',input_chars=0,
                        output_generated='',output_spoken='',first_token_ms=None,first_audio_ms=None,
                        speech_wall_ms=0.,speech_calls=0,status='completed',_start=time.perf_counter())
        self.trace.update(fields)
    def __enter__(self):
        self.previous=getattr(LOCAL,'trace',None);LOCAL.trace=self.trace
        return self.trace
    def __exit__(self,kind,error,tb):
        trace=self.trace
        if error is not None:trace['status']='error';trace['error']=str(error)
        elif self.cancel.is_set() and trace['status']=='completed':trace['status']='interrupted'
        trace['total_ms']=round((time.perf_counter()-trace.pop('_start'))*1000,2)
        trace['finished_at']=datetime.now(timezone.utc).isoformat()
        trace['input_chars']=len(trace.get('input') or '')
        trace['output_chars']=len(trace['output_generated'] or trace['output_spoken'])
        LOCAL.trace=self.previous
        try:append(trace)
        except (OSError,ValueError,TypeError) as failure:
            import logging
            logging.getLogger(__name__).warning('Cannot append response telemetry: %s',failure)
        return False


def overview(rows,n=10):
    valid=[r for r in rows if r.get('status')=='completed' and r.get('first_token_ms') is not None]
    if not valid:return 'Chưa có lượt model hoàn tất để so sánh. Lượt lỗi/ngắt/lệnh không gọi model được loại khỏi thống kê.'
    model=valid[-1].get('model')
    valid=[r for r in valid if r.get('model')==model]
    recent=valid[-n:];older=valid[:-n]
    def avg(group,key):
        values=[r[key] for r in group if isinstance(r.get(key),(int,float))]
        return statistics.mean(values) if values else None
    lines=[f'Model: {model or "không rõ"}. {len(valid)} lượt hoàn tất cùng model trong phạm vi đang xem.',
           f'{len(recent)} lượt gần nhất: tổng {avg(recent,"total_ms")/1000:.2f}s; chờ token đầu {avg(recent,"first_token_ms")/1000:.2f}s; input TB {avg(recent,"input_chars"):.0f} ký tự; output TB {avg(recent,"output_chars"):.0f} ký tự.']
    if not older:
        lines.append(f'Cần hơn {n} lượt hoàn tất cùng model để so sánh với lịch sử cũ.')
        return '\n'.join(lines)
    old=avg(older,'total_ms');new=avg(recent,'total_ms');delta=(new-old)/old*100 if old else 0
    lines.append(f'So với {len(older)} lượt cũ (TB {old/1000:.2f}s): {"chậm hơn" if delta>0 else "nhanh hơn"} {abs(delta):.1f}%.')
    # Fit time-vs-response index, separate from the old/recent mean comparison.
    if len(recent)>=3:
        ys=[r['total_ms'] for r in recent];xs=list(range(len(ys)));xm=statistics.mean(xs);ym=statistics.mean(ys)
        slope=sum((x-xm)*(y-ym) for x,y in zip(xs,ys))/sum((x-xm)**2 for x in xs)
        lines.append(f'Xu hướng {len(recent)} lượt gần nhất: '+('khá ổn định' if abs(slope)<ym*.03 else 'tăng dần' if slope>0 else 'giảm dần')+f' ({slope/1000:+.2f}s/lượt, ước lượng tuyến tính).')
    reasons=[]
    for key,label in [('prompt_tokens','Token đầu vào tăng'),('output_chars','Output dài hơn'),('speech_wall_ms','Thời gian tổng hợp + phát giọng tăng'),('load_ms','Thời gian nạp model tăng'),('prompt_eval_ms','Thời gian xử lý prompt tăng'),('eval_ms','Thời gian sinh token trên server tăng')]:
        a,b=avg(recent,key),avg(older,key)
        if a is not None and b is not None and a>b*1.15 and a-b> (50 if key.endswith('_ms') else 1):
            reasons.append(f'{label}: {b:.0f} → {a:.0f}'+(' ms' if key.endswith('_ms') else ''))
    lines.append('Nguyên nhân có thể liên quan (từ số đo): '+('; '.join(reasons) if reasons else 'chưa đủ bằng chứng xác định.'))
    if len({r.get('revision') for r in older+recent})>1:lines.append('Phạm vi có nhiều phiên bản code; dùng mã bản để đối chiếu thay đổi.')
    lines.append('Không suy ra lỗi CPU/GPU/mạng từ các số này. Tổng thời gian gồm cả đọc thoại; dữ liệu không chứng minh quan hệ nhân quả.')
    return '\n'.join(lines)
