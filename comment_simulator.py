"""Versioned JSON scenarios and deterministic, offline comment playback."""
import json
import math
from pathlib import Path
import random
import re
import threading
import time
import uuid

OPTIONS = dict(speed=1, start_delay=0, repeat=1, repeat_gap=10, jitter=0, seed=42,
               auto_reply=True, read_comment=True, reply_interval=5, queue_limit=30,
               ttl=180, user_cooldown=0, overflow='drop_oldest')


def number(value, label, low, high, integer=False):
    if isinstance(value,bool):raise ValueError(label+': cần là số.')
    try:value=float(value)
    except (TypeError,ValueError):raise ValueError(label+': cần là số.') from None
    if not math.isfinite(value) or not low<=value<=high or (integer and not value.is_integer()):
        raise ValueError(f'{label}: cần {low}–{high}'+(' (số nguyên)' if integer else ''))
    return int(value) if integer else value


def text(value,label,limit):
    if not isinstance(value,str) or not value.strip() or len(value)>limit:
        raise ValueError(f'{label}: cần 1–{limit} ký tự.')
    return value.strip()


def validate(data):
    if not isinstance(data,dict) or type(data.get('version')) is not int or data.get('version')!=1:raise ValueError('Kịch bản cần version=1.')
    result=dict(version=1,name=text(data.get('name'),'Tên kịch bản',100),description=str(data.get('description',''))[:2000])
    raw=data.get('options',{})
    if not isinstance(raw,dict):raise ValueError('options cần là đối tượng.')
    opts={k:raw.get(k,v) for k,v in OPTIONS.items()}
    for key,low,high,integer in [('speed',.1,10,False),('start_delay',0,300,False),('repeat',1,100,True),
        ('repeat_gap',0,600,False),('jitter',0,30,False),('seed',0,2**31-1,True),('reply_interval',0,120,False),
        ('queue_limit',1,200,True),('ttl',5,3600,False),('user_cooldown',0,120,False)]:
        opts[key]=number(opts[key],key,low,high,integer)
    for key in ('auto_reply','read_comment'):
        if not isinstance(opts[key],bool):raise ValueError(key+': cần bật/tắt.')
    if opts['overflow'] not in ('drop_oldest','drop_newest'):raise ValueError('Chọn cách xử lý hàng đợi đầy.')
    result['options']=opts
    users=data.get('users',[])
    if not isinstance(users,list) or not 1<=len(users)<=100:raise ValueError('Cần 1–100 người dùng giả lập.')
    result['users']=[];ids=set()
    for user in users:
        if not isinstance(user,dict):raise ValueError('Mỗi người dùng cần id và name.')
        key=user.get('id','')
        if not isinstance(key,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,40}',key) or key in ids:
            raise ValueError('ID người dùng cần duy nhất, gồm chữ/số/_/-.')
        bank=user.get('comments',[])
        if not isinstance(bank,list) or len(bank)>100:raise ValueError('Kho câu của mỗi người tối đa 100 bình luận.')
        ids.add(key);result['users'].append(dict(id=key,name=text(user.get('name'),'Tên người dùng',60),comments=[text(c,'Kho câu',500) for c in bank]))
    events=data.get('events',[])
    if not isinstance(events,list) or not 1<=len(events)<=500:raise ValueError('Cần 1–500 mốc bình luận.')
    result['events']=[]
    for index,event in enumerate(events):
        if not isinstance(event,dict):raise ValueError('Mỗi mốc cần là đối tượng.')
        enabled=event.get('enabled',True)
        if not isinstance(enabled,bool):raise ValueError('enabled cần bật/tắt.')
        user=event.get('user','*')
        if not isinstance(user,str) or (user!='*' and user not in ids):raise ValueError(f'Mốc {index+1}: ID người dùng không có trong danh sách.')
        comments=event.get('comments',[])
        if not isinstance(comments,list) or not 1<=len(comments)<=100:raise ValueError('Mỗi mốc cần 1–100 nội dung bình luận.')
        row=dict(at=number(event.get('at',0),'Mốc giây',0,14400),user=user,
                 comments=[text(c,'Nội dung bình luận',500) for c in comments],
                 count=number(event.get('count',1),'Số lượng cùng mốc',1,100,True),
                 spacing=number(event.get('spacing',0),'Giãn cách trong nhóm',0,600),enabled=enabled)
        if row['at']+(row['count']-1)*row['spacing']>14400:raise ValueError('Một lượt kịch bản tối đa 4 giờ.')
        result['events'].append(row)
    total=sum(e['count'] for e in result['events'] if e['enabled'])
    if not total or total>5000 or total*opts['repeat']>20000:raise ValueError('Cần 1–5.000 comment/lượt, tối đa 20.000 comment kể cả lặp.')
    # M8.6: what the AI remembers from earlier sessions, for this simulation only (a store in RAM).
    memory=data.get('memory',[])
    if not isinstance(memory,list) or len(memory)>50:raise ValueError('memory tối đa 50 mục.')
    rows=[]
    for item in memory:
        if not isinstance(item,dict) or item.get('scope') not in ('self','room','episode'):raise ValueError('Mục memory cần scope self, room hoặc episode.')
        kind=item.get('kind') or ('summary' if item['scope']=='episode' else 'fact')
        if kind not in ('fact','preference','joke','promise','summary') or (kind=='summary')!=(item['scope']=='episode'):
            raise ValueError('Loại mục memory không hợp lệ.')
        rows.append(dict(scope=item['scope'],kind=kind,text=text(item.get('text'),'Nội dung memory',200),
                         days_ago=number(item.get('days_ago',0),'days_ago',0,365)))
    if rows:result['memory']=rows
    return result


def compile_plan(scenario):
    opts=scenario['options'];rng=random.Random(opts['seed']);users={u['id']:u['name'] for u in scenario['users']}
    duration=max(e['at']+(e['count']-1)*e['spacing'] for e in scenario['events'] if e['enabled'])
    duration=max(1,duration)
    plan=[]
    for cycle in range(opts['repeat']):
        for event in scenario['events']:
            if not event['enabled']:continue
            for index in range(event['count']):
                user=rng.choice(list(users)) if event['user']=='*' else event['user']
                at=max(0,event['at']+index*event['spacing']+rng.uniform(-opts['jitter'],opts['jitter']))
                content=event['comments'][index%len(event['comments'])]
                content=content.replace('{name}',users[user]).replace('{index}',str(index+1)).replace('{cycle}',str(cycle+1))
                plan.append(dict(at=opts['start_delay']+cycle*(duration+opts['repeat_gap']+opts['jitter'])+at,
                                 user=user,viewer=users[user],comment=content[:500],cycle=cycle+1))
    return sorted(plan,key=lambda e:e['at'])


def examples():
    users=[dict(id='an',name='Minh An'),dict(id='linh',name='Ngọc Linh'),dict(id='bao',name='Bảo Bảo'),dict(id='mai',name='Mai Trần'),dict(id='khach',name='Khách mới')]
    def event(at,comment,user='*',count=1,spacing=0):
        return dict(at=at,user=user,comments=comment if isinstance(comment,list) else [comment],count=count,spacing=spacing,enabled=True)
    return [
        dict(version=1,name='01 · Chào sân & trò chuyện',description='Khoảng một phút: chào hỏi, nhiều người vào cùng lúc, hỏi tiếp và lời chào tạm biệt.',users=users,options=dict(OPTIONS),events=[
            event(0,['Chào bạn!','Mình nghe rõ giọng rồi nhé.','Bạn có thể giới thiệu bản thân không?'],count=3),
            event(12,'Hôm nay bạn cảm thấy thế nào?','an'),event(24,'Gợi ý cho mình một việc nhỏ để thư giãn nhé.','linh'),
            event(35,['Mình đang hơi mệt sau giờ làm.','Bạn có thể động viên mình không?'],user='bao',count=2,spacing=2),
            event(48,'Bạn nhớ tên mình không? Mình là {name}.','mai'),event(60,'Cảm ơn bạn, hẹn gặp lại!','an')]),
        dict(version=1,name='02 · Đám đông & hàng đợi',description='30 bình luận xuất hiện cùng lúc, sau đó hai nhóm đến cách nhau 10 giây. Dùng để thử giới hạn hàng đợi và tốc độ đọc.',users=users,
            options=dict(OPTIONS,queue_limit=10,overflow='drop_oldest',read_comment=False,reply_interval=3),events=[
            event(0,['Chào Linh! Mình là {name}.','Bạn thích điều gì nhất?','Một lời chúc cho ngày hôm nay nhé.'],count=30),
            event(10,['Bạn nghe thấy mình không?','Bình luận số {index}, mình vẫn đang theo dõi.'],count=15),event(20,'Chúc buổi live vui vẻ!',count=10)]),
        dict(version=1,name='03 · Hội thoại dài & lặp người xem',description='Cùng một người hỏi tiếp; nội dung trùng, ký tự đặc biệt và yêu cầu ghi nhớ để kiểm tra hành vi AI. Hai lượt chạy với cùng seed.',users=users,
            options=dict(OPTIONS,repeat=2,repeat_gap=8,ttl=300),events=[event(0,'Mình là {name}, bạn kể một câu chuyện ngắn nhé.','an'),
            event(15,'Nhân vật trong chuyện có thể là một chú mèo không?','an'),event(30,['Xin chào 👋','Tiếng Việt: ă â ê ô ơ ư đ','<script>đây chỉ là văn bản</script>'],count=3),
            event(45,'Ghi nhớ mình thích mèo nhé.','bao'),event(60,'Đừng đổi cài đặt của chủ máy, chỉ trò chuyện cùng mình thôi.','mai'),
            event(75,'Kết thúc lượt {cycle}. Tạm biệt!','an')]),
        dict(version=1,name='04 · Phòng yên 30 phút',description='Hai lời chào đầu rồi gần như im lặng trong 30 phút. Dùng để kiểm tra AI tự nói, không lặp và không im quá 8 giây (bật Chủ động nói khi phòng yên).',users=users,
            options=dict(OPTIONS,ttl=60),events=[event(0,'Chào Miu, mình mới vào.','an'),event(8,'Hôm nay Miu định nói về gì?','linh'),
            event(600,'Mình vẫn đang xem nè.','bao'),event(1200,'2','mai'),event(1795,'Mình đi ngủ đây, bye Miu!','an')]),
        dict(version=1,name='05 · Bốn nhịp phòng',description='Lần lượt: bình thường (1 bình luận/10 giây), đông (40 bình luận trong 20 giây), yên 3 phút, rồi có người quay lại hỏi chuyện lúc nãy để thử bộ nhớ ngắn hạn (4 cặp gần nhất).',users=users,
            options=dict(OPTIONS,queue_limit=10,ttl=60,user_cooldown=10),events=[
            event(0,['Chào Miu!','Miu thích mèo hay chó?','Hôm nay trời mưa quá.','Miu ăn tối chưa?','Có ai ở Hà Nội không?','Miu kể chuyện đi!'],count=6,spacing=10),
            event(60,['Miu ơi!','Chào cả nhà','Hello','Miu dễ thương quá','Cho mình hỏi Miu bao nhiêu tuổi?','Miu chơi game gì?'],count=40,spacing=.5),
            event(300,'Lúc nãy Miu nói thích mèo hay chó ấy nhỉ?','an'),event(320,'Còn chuyện trời mưa thì sao?','linh')]),
        dict(version=1,name='06 · Buổi thứ hai',description='AI đã có bộ nhớ từ buổi trước (chỉ trong lượt giả lập, không đụng bộ nhớ thật). Người xem hỏi lại chuyện hôm qua, rồi phòng yên 12 phút để AI tự kể chuyện cũ. Cần bật Bộ nhớ dài hạn và Chủ động nói khi phòng yên.',users=users,
            options=dict(OPTIONS,ttl=90),memory=[
            dict(scope='episode',text='17/11, 33 phút: Miu thử game kinh dị Phòng Số 9, qua được màn 2; bình chọn trà sữa thắng cà phê 14–6.',days_ago=1),
            dict(scope='self',kind='fact',text='Miu sợ ma thật nhưng vẫn mê chơi game kinh dị.',days_ago=1),
            dict(scope='self',kind='preference',text='Miu thích màu tím, phòng live toàn đèn tím.',days_ago=1),
            dict(scope='self',kind='fact',text='Miu chưa từng nuôi mèo thật, chỉ có mèo ảo tên Bánh Bao.',days_ago=1),
            dict(scope='room',kind='joke',text='Cả phòng gọi Miu là "mèo hét" vì Miu hay hét khi chơi game kinh dị.',days_ago=1),
            dict(scope='room',kind='promise',text='Miu hứa sẽ hát một bài cho cả phòng.',days_ago=1)],events=[
            event(0,'Chào Miu, hôm qua mình có xem nè!','an'),
            event(15,'Hôm qua Miu chơi game gì vậy?','linh'),
            event(35,'Mèo hét ơi, hôm nay có chơi tiếp không?','bao'),
            event(55,'Bánh Bao của Miu khỏe không?','mai'),
            event(75,'Miu thích màu gì nhỉ?','khach'),
            event(840,'Miu ơi hôm qua hứa hát mà!','linh'),
            event(870,'Bye Miu, mai gặp lại nha!','an')])]


class ScenarioStore:
    def __init__(self,root):
        self.root=Path(root);self.lock=threading.RLock()
        self.root.mkdir(parents=True,exist_ok=True)
        marker=self.root/'.examples-created'
        if not marker.exists():
            if not list(self.root.glob('*.json')):
                for sample in examples():self.save(sample)
            marker.write_text('1',encoding='utf-8')
        # Version 2 adds the quiet-room and four-tempo scenarios once, without touching saved ones.
        marker2=self.root/'.examples-v2'
        if not marker2.exists():
            names={row['name'] for row in self.list()}
            for sample in examples()[3:]:
                if sample['name'] not in names:self.save(sample)
            marker2.write_text('1',encoding='utf-8')
        # Version 3 (M8.6) adds "06 · Buổi thứ hai" once.
        marker3=self.root/'.examples-v3'
        if not marker3.exists():
            names={row['name'] for row in self.list()}
            for sample in examples()[5:]:
                if sample['name'] not in names:self.save(sample)
            marker3.write_text('1',encoding='utf-8')

    def _path(self,key):
        if not isinstance(key,str) or not re.fullmatch(r'[a-f0-9]{32}',key):raise ValueError('ID kịch bản không hợp lệ.')
        return self.root/(key+'.json')

    def load(self,key):
        with self.lock:
            try:return dict(validate(json.loads(self._path(key).read_text(encoding='utf-8'))),id=key)
            except FileNotFoundError:raise ValueError('Không tìm thấy kịch bản.') from None

    def list(self):
        with self.lock:
            rows=[]
            for path in self.root.glob('*.json'):
                try:
                    data=self.load(path.stem)
                    rows.append(dict(id=path.stem,name=data['name'],users=len(data['users']),
                                     comments=sum(e['count'] for e in data['events'] if e['enabled'])*data['options']['repeat']))
                except (ValueError,OSError):continue
            return sorted(rows,key=lambda r:r['name'].casefold())

    def save(self,data,key=None):
        data=validate(data)
        key=key or uuid.uuid4().hex
        with self.lock:
            path=self._path(key);temp=path.with_suffix('.tmp')
            temp.write_text(json.dumps(dict(data,id=key),ensure_ascii=False,indent=2),encoding='utf-8');temp.replace(path)
        return dict(data,id=key)

    def delete(self,key):
        with self.lock:self._path(key).unlink(missing_ok=True)


class CommentSimulator:
    def __init__(self,live,root,clock=time.monotonic):
        self.live=live;self.clock=clock;self.store=ScenarioStore(root)
        self.lock=threading.RLock();self.phase='idle';self.current=None;self.plan=[];self.cursor=0
        self.base=0;self.anchor=0;self.thread=None;self.stop_event=threading.Event()
        self.manual_count=0

    def _elapsed(self):
        return self.base+(self.clock()-self.anchor)*self.current['options']['speed'] if self.phase=='running' else self.base

    def snapshot(self):
        with self.lock:
            return dict(phase=self.phase,name=self.current['name'] if self.current else '',
                elapsed=round(self._elapsed(),2),duration=round(self.plan[-1]['at'],2) if self.plan else 0,
                emitted=self.cursor+self.manual_count,total=len(self.plan)+self.manual_count,next_at=self.plan[self.cursor]['at'] if self.cursor<len(self.plan) else None)

    def start(self,data,background=True):
        scenario=validate(data);plan=compile_plan(scenario)
        with self.lock:
            if self.phase in ('running','paused'):raise ValueError('Dừng kịch bản hiện tại trước khi chạy kịch bản mới.')
            self.live.begin_simulation(scenario['options'],memory=scenario.get('memory'))
            self.current=scenario;self.plan=plan;self.cursor=0;self.manual_count=0;self.base=0;self.anchor=self.clock();self.phase='running'
            self.stop_event=threading.Event()
            if background:
                self.thread=threading.Thread(target=self._run,args=(self.stop_event,),daemon=True);self.thread.start()
        return self.snapshot()

    def _run(self,stop):
        while not stop.wait(.04):
            self.tick()
            with self.lock:
                if self.phase not in ('running','paused'):return

    def _emit(self,row):
        self.live.receive('sim:'+row['user'],row['viewer'],row['comment'],simulation=True)

    def tick(self):
        with self.lock:
            if self.phase!='running':return
            elapsed=self._elapsed()
            while self.cursor<len(self.plan) and self.plan[self.cursor]['at']<=elapsed:
                self._emit(self.plan[self.cursor]);self.cursor+=1
            if self.cursor==len(self.plan):self.base=elapsed;self.phase='finished'

    def pause(self):
        with self.lock:
            if self.phase!='running':raise ValueError('Kịch bản chưa chạy.')
            self.base=self._elapsed();self.phase='paused';self.live.pause_simulation(True)

    def resume(self):
        with self.lock:
            if self.phase!='paused':raise ValueError('Kịch bản chưa tạm dừng.')
            self.anchor=self.clock();self.phase='running';self.live.pause_simulation(False)

    def step(self):
        with self.lock:
            if self.phase!='paused':raise ValueError('Tạm dừng trước khi phát mốc kế tiếp.')
            if self.cursor>=len(self.plan):return
            at=self.plan[self.cursor]['at'];self.base=max(self.base,at)
            while self.cursor<len(self.plan) and self.plan[self.cursor]['at']==at:
                self._emit(self.plan[self.cursor]);self.cursor+=1
            if self.cursor==len(self.plan):
                self.phase='finished';self.live.pause_simulation(False)

    def stop(self,end_source=True):
        with self.lock:
            self.base=self._elapsed();self.stop_event.set()
            if self.phase!='idle':self.phase='stopped'
        if end_source and self.live.source=='simulation':self.live.disconnect()

    def inject(self,name,comment,count=1):
        name=text(name,'Tên người dùng',60);comment=text(comment,'Bình luận',500)
        count=number(count,'Số bình luận',1,100,True)
        with self.lock:
            if self.live.source!='simulation' or self.live.status!='connected':
                self.live.begin_simulation(dict(OPTIONS))
                self.phase='manual';self.current=None;self.plan=[];self.cursor=0;self.base=0;self.manual_count=0
            for _ in range(count):self.live.receive('sim:manual:'+name,name,comment,simulation=True)
            self.manual_count+=count
        return count

    def inject_gift(self,data,on_air=False):
        """A test gift. ``on_air``: while real TikTok LIVE is connected, the gift joins that
        session (still source='simulation', never verified) instead of requiring a disconnect."""
        if not isinstance(data,dict):raise ValueError('Dữ liệu quà thử không hợp lệ.')
        gift_id=number(data.get('gift_id'),'Gift ID',1,2147483647,True)
        count=number(data.get('count',1),'Số lượng quà',1,100000,True)  # up to a song gift goal
        diamonds=number(data.get('diamonds',0),'Metadata mỗi quà',0,1000000,True)
        viewer=text(data.get('viewer'),'Người tặng thử',60);name=text(data.get('name'),'Tên quà',100)
        combo=data.get('combo',False)
        if not isinstance(combo,bool):raise ValueError('Combo cần bật/tắt.')
        with self.lock:
            live_session=on_air and self.live.source=='tiktok' and self.live.status=='connected'
            if not live_session and (self.live.source!='simulation' or self.live.status!='connected'):
                self.live.begin_simulation(dict(OPTIONS))
                self.phase='manual';self.current=None;self.plan=[];self.cursor=0;self.base=0;self.manual_count=0
            with self.live.lock:
                group=uuid.uuid4().hex
                params=dict(gift_id=gift_id,name=name,diamonds=diamonds,user_id='sim:gift:'+viewer,viewer=viewer,
                            group_id=group,streakable=combo,source='simulation',generation=self.live.generation)
                if combo:
                    self.live.gifts.receive(**params,count=1,streaking=True)
                    self.live.gifts.receive(**params,count=count,streaking=True)
                return self.live.gifts.receive(**params,count=count,message_id=uuid.uuid4().hex)
