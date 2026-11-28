"""Loopback-only VRM viewer bridge. Tk publishes snapshots; HTTP never touches Tk."""
import json
import os
import secrets
import struct
import threading
import webbrowser
import time
from avatar_actions import ActionSettings, validate_motion
from appearance import Appearance,THEMES
from http.server import ThreadingHTTPServer, SimpleHTTPRequestHandler
from pathlib import Path
from urllib.parse import urlsplit, unquote, parse_qs
import tempfile

ROOT=Path(__file__).resolve().parent
MAX_MODEL=100*1024*1024
INTERACTION_PHASES=('idle','listening','thinking','speaking','working','success','error')

# Talking sway of the avatar (avatar_web/sway.mjs): on/off, strength, rhythm, share kept at rest.
SWAY_DEFAULTS=dict(sway=True,sway_strength=1.,sway_speed=1.,sway_idle=.3)
SWAY_LIMITS=dict(sway_strength=(0,2),sway_speed=(.5,2),sway_idle=(0,1))

def sway_preferences(value,current):
    """The sway fields of a POST to /api/animation-settings; missing fields keep ``current``."""
    import math
    out={}
    enabled=value.get('sway',current.get('sway',SWAY_DEFAULTS['sway']))
    if not isinstance(enabled,bool):raise ValueError('sway cần là true hoặc false')
    out['sway']=enabled
    for key,(low,high) in SWAY_LIMITS.items():
        raw=value.get(key,current.get(key,SWAY_DEFAULTS[key]))
        if isinstance(raw,bool):raise ValueError(f'{key}: {low}–{high}')
        number=float(raw)
        if not math.isfinite(number) or not low<=number<=high:raise ValueError(f'{key}: {low}–{high}')
        out[key]=number
    return out

def infer_phase(audio,status):
    """Compatibility fallback for clients that do not publish structured phases."""
    text=str(status).casefold()
    if audio>.008:return 'speaking'
    if 'lỗi' in text or 'thất bại' in text:return 'error'
    if 'suy nghĩ' in text or 'chuẩn bị phản hồi' in text:return 'thinking'
    if 'đang xử lý' in text or 'đang thực hiện' in text:return 'working'
    return 'idle'

WINDOWS_RESERVED={'CON','PRN','AUX','NUL',*(f'COM{i}' for i in range(1,10)),*(f'LPT{i}' for i in range(1,10))}

def converted_motion_name(name):
    """A safe file stem for a clip converted from FBX (data/converted-motions/<stem>.vrma)."""
    stem=''.join(c if c.isalnum() or c in ' -_' else '_' for c in str(name)).strip(' ._')[:60] or 'Mixamo'
    return '_'+stem if stem.split('.')[0].upper() in WINDOWS_RESERVED else stem

def validate_vrm(data):
    if len(data)<20 or data[:4]!=b'glTF':
        raise ValueError('Cần tệp VRM dạng GLB hợp lệ')
    version,length,chunk_length,kind=struct.unpack_from('<IIII',data,4)
    if version!=2 or length!=len(data) or kind!=0x4E4F534A or chunk_length>len(data)-20:
        raise ValueError('Cấu trúc GLB không hợp lệ')
    doc=json.loads(data[20:20+chunk_length])
    extensions=doc.get('extensions',{})
    if not ('VRM' in extensions or 'VRMC_vrm' in extensions):
        raise ValueError('Model không có extension VRM 0.x/1.0')
    for entry in doc.get('buffers',[])+doc.get('images',[]):
        if 'uri' in entry and not entry['uri'].startswith('data:'):
            raise ValueError('Chỉ hỗ trợ VRM nhúng toàn bộ texture/buffer, không dùng URI ngoài')
    return doc

class AvatarServer:
    def __init__(self,ui,root=ROOT):
        self.ui=ui
        self.root=Path(root)
        self.appearance=getattr(ui,'appearance',None) or Appearance(self.root/'data/appearance.json')
        self.model=self.root/'data/avatar.vrm'
        self.token=secrets.token_urlsafe(24)
        self.lock=threading.Lock()
        self.state=dict(audio=0.,status='Đang kết nối')
        self.subtitle=''
        self.speech_comment=None
        self.speech_comment_fade=False
        self.phase='idle'
        self.phase_sequence=0
        self.phase_at=time.time()
        self.phase_explicit=False
        self.action_settings=getattr(ui,'action_settings',None) or ActionSettings(self.root/'data/avatar-actions')
        self.events=[]
        self.sequence=0
        self.epoch=0
        self.speech_end=0
        self.speech_end_sequence=0
        from live_outputs import LiveOutputs
        self.outputs=LiveOutputs.from_env()
        self.idles=ActionSettings(self.root/'data/avatar-idles')
        self.rest=ActionSettings(self.root/'data/avatar-rest')
        self.converted=self.root/'data/converted-motions'  # FBX → VRMA made in the studio, for the action dialog
        self.preference_path=self.root/'data/avatar-preferences.json'
        self.view_path=self.root/'data/avatar-view.json'
        self.chat_path=self.root/'data/conversation.sqlite3'  # the private chat's memory (M11 Memory tab)
        self.view_settings=dict(focusMode=False,menuHidden=False,camera='full')
        if self.view_path.exists():
            try:self.view_settings.update(json.loads(self.view_path.read_text(encoding='utf-8')))
            except (ValueError,OSError):pass
        self.preferences=dict(idle_interval=10.,lip_delay=0.,lip_gate=.003,lip_smoothing=25.,gain=5.,reactions=True,
                              **SWAY_DEFAULTS)
        if self.preference_path.exists():self.preferences.update(json.loads(self.preference_path.read_text(encoding='utf-8')))
        owner=self
        class Handler(SimpleHTTPRequestHandler):
            def __init__(self,*args,**kwargs):
                super().__init__(*args,directory=str(owner.root/'avatar_web'),**kwargs)
            def log_message(self,*args): pass
            def json_response(self,value,status=200):
                data=json.dumps(value,ensure_ascii=False).encode()
                self.send_response(status)
                self.send_header('Content-Type','application/json; charset=utf-8')
                self.send_header('Cache-Control','no-store')
                self.send_header('Content-Length',str(len(data)))
                self.end_headers()
                try:self.wfile.write(data)
                except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
            def allowed(self):
                return self.headers.get('Host')==f'127.0.0.1:{owner.http.server_port}'
            def do_GET(self):
                if not self.allowed():
                    self.send_error(403); return
                path=urlsplit(self.path).path
                if path in ('/','/index.html'):
                    theme=owner.appearance.reload()
                    scheme='light' if theme in ('light','warm') else 'dark'
                    page=(owner.root/'avatar_web/index.html').read_text(encoding='utf-8-sig').replace('<html lang="vi">',f'<html lang="vi" data-theme="{theme}" style="color-scheme:{scheme}">')
                    data=page.encode('utf-8');self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers()
                    try:self.wfile.write(data)
                    except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
                    return
                if path=='/stage.html':
                    # Stage = the 3D viewer with every control removed. LIVE Studio or OBS captures it.
                    theme=owner.appearance.reload()
                    query=parse_qs(urlsplit(self.path).query)
                    classes=['stage-mode']
                    live=getattr(owner.ui,'live_comments',None)
                    if query.get('comments',[''])[0]=='1' or (live and live.settings.get('show_stage_comments')):
                        classes.append('stage-comments')
                    if query.get('camera',[''])[0]=='1':classes.append('stage-unlocked')
                    page=(owner.root/'avatar_web/index.html').read_text(encoding='utf-8-sig')
                    page=page.replace('<html lang="vi">',f'<html lang="vi" data-theme="{theme}" style="color-scheme:dark">')
                    page=page.replace('<body>',f'<body class="{" ".join(classes)}">',1)
                    page=page.replace('</head>','<link rel="stylesheet" href="/stage.css">\n<link rel="stylesheet" href="/song-strip.css">\n<link rel="stylesheet" href="/leaderboard.css">\n</head>',1)
                    page=page.replace('</body>','<script type="module" src="/stage.mjs"></script>\n</body>',1)
                    page=page.replace('<title>Linh • Avatar Studio</title>','<title>Sân khấu • AI VTuber</title>')
                    data=page.encode('utf-8');self.send_response(200);self.send_header('Content-Type','text/html; charset=utf-8');self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers()
                    try:self.wfile.write(data)
                    except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
                    return
                if path=='/api/live/events':
                    # Server-Sent Events for the control room: one JSON snapshot whenever it changes.
                    token=parse_qs(urlsplit(self.path).query).get('token',[''])[0]
                    if token!=owner.token:self.send_error(403);return
                    live=getattr(owner.ui,'live_comments',None)
                    if live is None:self.send_error(503);return
                    self.send_response(200);self.send_header('Content-Type','text/event-stream');self.send_header('Cache-Control','no-store');self.end_headers()
                    last='';beat=time.monotonic()
                    try:
                        while not owner.closed:
                            with owner.lock:subtitle=owner.subtitle
                            data=json.dumps(dict(live.snapshot(),ready=bool(getattr(owner.ui,'is_ready',False)),
                                                 outputs=owner.outputs.snapshot(),subtitle=subtitle),ensure_ascii=False,default=str)
                            if data!=last:
                                self.wfile.write(b'data: '+data.encode('utf-8')+b'\n\n');self.wfile.flush();last=data;beat=time.monotonic()
                            elif time.monotonic()-beat>15:
                                self.wfile.write(b': keep-alive\n\n');self.wfile.flush();beat=time.monotonic()
                            time.sleep(.25)
                    except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError,OSError):pass
                    return
                if path=='/api/state':
                    with owner.lock:
                        snapshot=dict(owner.state,speech_comment=owner.speech_comment,speech_comment_fade=owner.speech_comment_fade,phase=owner.phase,phase_seq=owner.phase_sequence,phase_at=owner.phase_at,theme=owner.appearance.reload(),sequence=owner.sequence,epoch=owner.epoch,speech_end=owner.speech_end,speech_end_sequence=owner.speech_end_sequence,
                                      events=[e for e in owner.events if time.time()-e['time']<15])
                    self.json_response(snapshot); return
                if path=='/api/live':
                    if self.headers.get('X-Avatar-Token')!=owner.token:
                        self.send_error(403);return
                    live=getattr(owner.ui,'live_comments',None)
                    if live is None:self.send_error(503);return
                    self.json_response(dict(live.snapshot(),ready=bool(getattr(owner.ui,'is_ready',False)),
                                            outputs=owner.outputs.snapshot()));return
                if path=='/healthz':
                    if self.headers.get('X-Avatar-Token')!=owner.token:
                        self.send_error(403);return
                    live=getattr(owner.ui,'live_comments',None)
                    snapshot=live.snapshot() if live else {}
                    self.json_response(dict(engine_ready=bool(getattr(owner.ui,'is_ready',False)),
                        tiktok=snapshot.get('status','inactive'), source=snapshot.get('source'),
                        storage=snapshot.get('director',{}).get('storage','inactive'),
                        game=snapshot.get('game',{}).get('status','inactive'),
                        outputs=owner.outputs.snapshot()));return
                if path in ('/api/live/memory/sessions','/api/live/memory/session','/api/chat/memory'):
                    # M11: sessions (one per Connect) and the private chat's memory, for the Memory tab.
                    if self.headers.get('X-Avatar-Token')!=owner.token:
                        self.send_error(403);return
                    try:
                        if path=='/api/chat/memory':
                            import memory_admin
                            self.json_response(memory_admin.chat_memory(owner.chat_path));return
                        live=getattr(owner.ui,'live_comments',None)
                        if live is None:self.send_error(503);return
                        if path.endswith('/sessions'):self.json_response(live.memory_sessions())
                        else:self.json_response(live.memory_session_detail(parse_qs(urlsplit(self.path).query).get('id',[''])[0]))
                    except (ValueError,TypeError,OSError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if path in ('/api/live/memory','/api/live/memory/export'):
                    # M8.5: the long-term store, loaded on demand by the Memory tab.
                    if self.headers.get('X-Avatar-Token')!=owner.token:
                        self.send_error(403);return
                    live=getattr(owner.ui,'live_comments',None)
                    if live is None:self.send_error(503);return
                    try:
                        if path.endswith('/export'):
                            data=json.dumps(live.memory_export(),ensure_ascii=False,indent=1).encode('utf-8')
                            self.send_response(200);self.send_header('Content-Type','application/json; charset=utf-8')
                            self.send_header('Content-Disposition','attachment; filename="live-memory.json"')
                            self.send_header('Cache-Control','no-store');self.send_header('Content-Length',str(len(data)));self.end_headers()
                            self.wfile.write(data);return
                        query=parse_qs(urlsplit(self.path).query)
                        first=lambda name:query.get(name,[''])[0]
                        self.json_response(live.memory_list(scope=first('scope'),status=first('status'),text=first('q'),
                                                            latest=first('latest')=='1',offset=first('offset') or 0))
                    except (ValueError,TypeError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if path=='/api/live/profiles':
                    if self.headers.get('X-Avatar-Token')!=owner.token:
                        self.send_error(403);return
                    live=getattr(owner.ui,'live_comments',None)
                    if live is None:self.send_error(503);return
                    self.json_response(live.profiles());return
                if path=='/api/live/overlay':
                    live=getattr(owner.ui,'live_comments',None)
                    game=live.game.snapshot() if live and live.game else None
                    if game:
                        game={key:game[key] for key in ('status','board','score','max_tile','vote','last_move')}
                    with owner.lock:
                        subtitle=owner.subtitle
                    segment=None
                    if live and live.director:
                        with live.lock:
                            segment=dict(poll=live.director.poll.snapshot(),quiz=live.director.quiz.snapshot())
                    gift=None
                    if live:
                        latest=live.gifts.snapshot().get('events',[])[-1:]
                        if latest and latest[0].get('age',99)<=8:
                            gift=dict(viewer=latest[0]['viewer'],name=latest[0]['gift']['name'],count=latest[0]['gift']['count'],verified=latest[0].get('verified'))
                    songs=live.songs.overlay(live.gifts.song_count(),live.source) if live else None
                    board=live.leaderboard_view() if live else None
                    self.json_response(dict(subtitle=subtitle,game=game,segment=segment,gift=gift,songs=songs,leaderboard=board));return
                if path.startswith('/song-gift-image/'):
                    # Public like the overlay: the four song-gift pictures shown on the stage.
                    live=getattr(owner.ui,'live_comments',None)
                    try:
                        if live is None:raise ValueError('no live')
                        file,kind=live.songs.image(path[len('/song-gift-image/'):])
                        data=file.read_bytes()
                    except (ValueError,OSError):self.send_error(404);return
                    self.send_response(200);self.send_header('Content-Type',kind);self.send_header('Content-Length',str(len(data)))
                    self.send_header('Cache-Control','max-age=86400');self.send_header('X-Content-Type-Options','nosniff')
                    self.send_header('Content-Security-Policy',"default-src 'none'; style-src 'unsafe-inline'; sandbox");self.end_headers()
                    try:self.wfile.write(data)
                    except (BrokenPipeError,ConnectionResetError,ConnectionAbortedError):pass
                    return
                if path.startswith('/song-gift-motion/') and path.endswith('.vrma'):
                    # A song slot's own dance (not in the AI action list), like /action/<id>.vrma.
                    live=getattr(owner.ui,'live_comments',None)
                    try:clip=live.songs.motion(path[len('/song-gift-motion/'):-len('.vrma')]) if live else None
                    except ValueError:clip=None
                    if not clip:self.send_error(404);return
                    data=clip.read_bytes();self.send_response(200);self.send_header('Content-Type','model/gltf-binary')
                    self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
                if path=='/api/gift-menu':
                    # Avatar 3D test gift menu: what can be clicked, and where a click lands.
                    if self.headers.get('X-Avatar-Token')!=owner.token:self.send_error(403);return
                    live=getattr(owner.ui,'live_comments',None)
                    if live is None:self.send_error(503);return
                    from song_gifts import gift_menu
                    self.json_response(dict(gifts=gift_menu(live.songs,live.gifts.snapshot()['catalog']),**owner.gift_target(live)));return
                if path=='/api/song-gifts':
                    if self.headers.get('X-Avatar-Token')!=owner.token:self.send_error(403);return
                    live=getattr(owner.ui,'live_comments',None)
                    if live is None:self.send_error(503);return
                    self.json_response(dict(live.songs.snapshot(live.gifts.song_count()),catalog=live.gifts.snapshot()['catalog'],
                                            actions=[dict(id=r['id'],name=r['name']) for r in owner.action_settings.snapshot() if r['enabled']]));return
                if path=='/api/scenarios':
                    if self.headers.get('X-Avatar-Token')!=owner.token:self.send_error(403);return
                    live=getattr(owner.ui,'live_comments',None)
                    if live is None:self.send_error(503);return
                    try:
                        key=parse_qs(urlsplit(self.path).query).get('id',[None])[0]
                        self.json_response(live.simulator.store.load(key) if key else live.simulator.store.list())
                    except (ValueError,OSError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if path=='/api/gifts':
                    if self.headers.get('X-Avatar-Token')!=owner.token:self.send_error(403);return
                    live=getattr(owner.ui,'live_comments',None)
                    if live is None:self.send_error(503);return
                    self.json_response(dict(live.gifts.snapshot(),actions=[dict(id=r['id'],name=r['name']) for r in owner.action_settings.snapshot() if r['enabled']]));return
                if path=='/api/actions':
                    rows=[dict(id=r['id'],name=r['name'],emotion=r['emotion'],url='/action/'+r['id']+'.vrma') for r in owner.action_settings.snapshot() if r['enabled']]
                    self.json_response(rows); return
                if path=='/api/animation-settings':
                    rest=owner.rest.snapshot()
                    self.json_response(dict(preferences=owner.preferences,idles=[dict(id=r['id'],name=r['name']) for r in owner.idles.snapshot()],rest=dict(id=rest[0]['id'],name=rest[0]['name']) if rest else None));return
                if path=='/api/view-settings':
                    self.json_response(owner.view_settings);return
                if path=='/api/appearance':
                    self.json_response(dict(theme=owner.appearance.reload()));return
                if path.startswith('/rest/') and path.endswith('.vrma'):
                    clip=owner.rest.file(path[len('/rest/'):-len('.vrma')])
                    if not clip:self.send_error(404);return
                    data=clip.read_bytes();self.send_response(200);self.send_header('Content-Type','model/gltf-binary');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
                if path.startswith('/idle/') and path.endswith('.vrma'):
                    clip=owner.idles.file(path[len('/idle/'):-len('.vrma')])
                    if not clip:self.send_error(404);return
                    data=clip.read_bytes();self.send_response(200);self.send_header('Content-Type','model/gltf-binary');self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
                if path.startswith('/action/') and path.endswith('.vrma'):
                    action_id=path[len('/action/'):-len('.vrma')]
                    clip=owner.action_settings.file(action_id)
                    if not clip:self.send_error(404);return
                    data=clip.read_bytes()
                    self.send_response(200);self.send_header('Content-Type','model/gltf-binary')
                    self.send_header('Content-Length',str(len(data)));self.end_headers();self.wfile.write(data);return
                if path=='/api/model-info':
                    self.json_response(dict(exists=owner.model.exists())); return
                if path=='/model.vrm':
                    if not owner.model.exists(): self.send_error(404); return
                    self.send_response(200)
                    self.send_header('Content-Type','model/gltf-binary')
                    self.send_header('Content-Length',str(owner.model.stat().st_size))
                    self.send_header('Cache-Control','no-store')
                    self.end_headers()
                    with owner.model.open('rb') as source:
                        import shutil
                        shutil.copyfileobj(source,self.wfile)
                    return
                target=(owner.root/'avatar_web'/unquote(path).lstrip('/')).resolve()
                base=(owner.root/'avatar_web').resolve()
                if path=='/': self.path='/index.html'
                elif not target.is_relative_to(base) or not target.is_file():
                    self.send_error(404); return
                super().do_GET()
            def do_POST(self):
                expected=f'http://127.0.0.1:{owner.http.server_port}'
                if not self.allowed() or self.headers.get('Origin')!=expected or self.headers.get('X-Avatar-Token')!=owner.token:
                    self.send_error(403); return
                path=urlsplit(self.path).path
                if path=='/api/gifts':
                    try:
                        live=getattr(owner.ui,'live_comments',None)
                        if live is None:self.send_error(503);return
                        size=int(self.headers.get('Content-Length','0'))
                        if not 0<size<=256*1024:raise ValueError('Cài đặt quà tối đa 256 KB')
                        data=json.loads(self.rfile.read(size))
                        if not isinstance(data,dict):raise ValueError('Yêu cầu không hợp lệ')
                        if data.get('action')=='save':
                            from gift_interactions import GiftInteractions
                            value=GiftInteractions.validate(data.get('settings'))
                            for rule in [value['default']]+value['rules']:
                                if rule['action_id'] and not owner.action_settings.file(rule['action_id']):raise ValueError('Hành động được chọn đã bị xóa hoặc tắt.')
                            live.gifts.configure(value)
                        elif data.get('action')=='test':live.simulator.inject_gift(data.get('gift'))
                        else:raise ValueError('Thao tác quà không hợp lệ')
                        self.json_response(dict(ok=True,**live.gifts.snapshot()))
                    except (ValueError,TypeError,OSError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if path=='/api/gift-menu':
                    try:
                        live=getattr(owner.ui,'live_comments',None)
                        if live is None:self.send_error(503);return
                        size=int(self.headers.get('Content-Length','0'))
                        if not 0<size<=4096:raise ValueError('Yêu cầu tối đa 4 KB')
                        data=json.loads(self.rfile.read(size))
                        if not isinstance(data,dict):raise ValueError('Yêu cầu không hợp lệ')
                        gift=dict(gift_id=data.get('gift_id'),name=data.get('name'),count=data.get('count',1),
                                  viewer=data.get('viewer') or 'Người xem thử',diamonds=data.get('coins',0) or 0)
                        row_id=live.simulator.inject_gift(gift,on_air=True)
                        row=next((r for r in live.gifts.rows if r['id']==row_id),None) if row_id else None
                        slot=live.songs.match(gift['gift_id'],gift['name'])  # goal progress for the menu's message
                        goal=dict(goal=slot['goal'],count=live.songs.progress['simulation'][slot['index']]) if slot else {}
                        self.json_response(dict(ok=True,state=row['state'] if row else 'duplicate',
                                                song=(row.get('_song') or {}).get('song') if row else None,
                                                **goal,**owner.gift_target(live)))
                    except (ValueError,TypeError,OSError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if path in ('/api/background-music','/api/background-music/file'):
                    try:
                        live=getattr(owner.ui,'live_comments',None)
                        if live is None:self.send_error(503);return
                        music=live.music
                        size=int(self.headers.get('Content-Length','0'))
                        if path.endswith('/file'):
                            from background_music import FILE_MAX
                            if not 0<size<=FILE_MAX:raise ValueError('Tệp nhạc nền tối đa 100 MB')
                            query=parse_qs(urlsplit(self.path).query)
                            music.put_file(self.rfile.read(size),query.get('name',[''])[0])
                        else:
                            if not 0<size<=4096:raise ValueError('Yêu cầu tối đa 4 KB')
                            data=json.loads(self.rfile.read(size))
                            if not isinstance(data,dict):raise ValueError('Yêu cầu không hợp lệ')
                            if data.get('action')=='save':music.configure(data.get('settings'))
                            elif data.get('action')=='clear_file':music.clear_file()
                            else:raise ValueError('Thao tác nhạc nền không hợp lệ')
                        self.json_response(dict(ok=True,music=music.snapshot()))
                    except (ValueError,TypeError,OSError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if path in ('/api/song-gifts','/api/song-gifts/file'):
                    try:
                        live=getattr(owner.ui,'live_comments',None)
                        if live is None:self.send_error(503);return
                        songs=live.songs
                        size=int(self.headers.get('Content-Length','0'))
                        if path.endswith('/file'):
                            from song_gifts import AUDIO_MAX
                            if not 0<size<=AUDIO_MAX:raise ValueError('Tệp tối đa 40 MB')
                            query=parse_qs(urlsplit(self.path).query);first=lambda key:query.get(key,[''])[0]
                            songs.put_file(first('slot'),first('kind'),self.rfile.read(size),first('name'))
                        else:
                            if not 0<size<=64*1024:raise ValueError('Yêu cầu tối đa 64 KB')
                            data=json.loads(self.rfile.read(size))
                            if not isinstance(data,dict):raise ValueError('Yêu cầu không hợp lệ')
                            action=data.get('action')
                            if action=='save':
                                value=songs.validate(data.get('settings'),songs.settings)
                                for slot in value['slots']:
                                    if slot['action_id'] and not owner.action_settings.file(slot['action_id']):
                                        raise ValueError('Động tác của bài “'+slot['song']+'” đã bị xóa hoặc tắt.')
                                songs.configure(value)
                            elif action=='clear_file':songs.clear_file(data.get('slot'),data.get('kind'))
                            elif action=='reset_progress':
                                songs.reset_progress(data.get('slot'),'simulation' if data.get('source')=='simulation' else 'tiktok')
                            elif action=='test':
                                index,slot=songs._slot(data.get('slot'))
                                if not songs.settings['enabled']:raise ValueError('Đang tắt quà bài hát.')
                                if not songs.audio_path(slot):raise ValueError('Ô này chưa có tệp nhạc.')
                                live.simulator.inject_gift(dict(gift_id=slot['gift_id'] or 990001+index,
                                                                name=slot['gift_name'] or slot['label'] or 'Quà thử',
                                                                viewer='Người xem thử',count=1,diamonds=slot['coins']))
                            else:raise ValueError('Thao tác quà bài hát không hợp lệ')
                        self.json_response(dict(ok=True,**songs.snapshot(live.gifts.song_count())))
                    except (ValueError,TypeError,OSError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if path=='/api/simulator':
                    try:
                        live=getattr(owner.ui,'live_comments',None)
                        if live is None:self.send_error(503);return
                        size=int(self.headers.get('Content-Length','0'))
                        if not 0<size<=512*1024:raise ValueError('Kịch bản tối đa 512 KB')
                        value=json.loads(self.rfile.read(size))
                        if not isinstance(value,dict):raise ValueError('Yêu cầu không hợp lệ')
                        sim=live.simulator;action=value.get('action');extra={}
                        if action=='save':extra['scenario']=sim.store.save(value.get('scenario'),value.get('id'))
                        elif action=='validate':
                            from comment_simulator import validate
                            extra['scenario']=validate(value.get('scenario'))
                        elif action=='delete':sim.store.delete(value.get('id'))
                        elif action=='start':sim.start(value.get('scenario'))
                        elif action=='pause':sim.pause()
                        elif action=='resume':sim.resume()
                        elif action=='step':sim.step()
                        elif action=='stop':sim.stop()
                        elif action=='restart':
                            current=sim.current
                            if current is None:raise ValueError('Chưa có kịch bản để chạy lại.')
                            sim.stop();sim.start(current)
                        elif action=='inject':sim.inject(value.get('name'),value.get('comment'),value.get('count',1))
                        elif action=='clear':live.clear_pending()
                        else:raise ValueError('Thao tác giả lập không hợp lệ')
                        self.json_response(dict(ok=True,simulation=sim.snapshot(),**extra))
                    except (ValueError,TypeError,OSError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if path=='/api/live':
                    try:
                        live=getattr(owner.ui,'live_comments',None)
                        if live is None:self.send_error(503);return
                        size=int(self.headers.get('Content-Length','0'))
                        if not 0<size<=4096:raise ValueError('Yêu cầu tối đa 4 KB')
                        value=json.loads(self.rfile.read(size))
                        if not isinstance(value,dict):raise ValueError('Yêu cầu không hợp lệ')
                        action=value.get('action')
                        if action in ('save','connect'):
                            settings=value.get('settings',{})
                            if not isinstance(settings,dict):raise ValueError('Cài đặt không hợp lệ')
                            live.configure(settings)
                            if action=='connect':live.connect()
                        elif action=='disconnect':live.disconnect()
                        elif action=='leaderboard_reset':live.reset_leaderboard()
                        elif action in ('memory_session_delete','memory_reset','chat_memory_delete'):
                            # M11: delete one session, one private memory, or everything.
                            import memory_admin
                            chat=owner.chat_path
                            if action=='memory_session_delete':
                                result=live.delete_memory_session(value.get('session_id'))
                            else:
                                if action=='memory_reset' and value.get('confirm')!='XÓA':
                                    raise ValueError('Gõ XÓA để xác nhận reset toàn bộ bộ nhớ.')
                                gate=getattr(owner.ui,'history_gate',None)
                                if gate is not None and not gate.acquire(blocking=False):
                                    raise ValueError('AI đang trả lời. Dừng AI hoặc chờ hết lượt rồi thử lại.')
                                try:
                                    if action=='chat_memory_delete':result=memory_admin.delete_chat_memory(chat,value.get('id'))
                                    else:result=dict(live.reset_memory(),chat=memory_admin.reset_chat(chat))
                                finally:
                                    if gate is not None:gate.release()
                            self.json_response(dict(ok=True,result=result));return
                        elif action=='reply':live.select(value.get('id'))
                        elif action=='clear':live.clear_pending()
                        elif action=='scene':
                            if not owner.outputs.scene(value.get('scene')):
                                raise ValueError('Scene OBS chưa được cấu hình hoặc không nằm trong danh sách cho phép.')
                        elif action in ('pause','resume','mute','unmute','stop_speech','topic','forget',
                                        'game_start','game_stop','game_vote','game_step','brb','back','ending',
                                        'say','forget_pair','clear_memory','clear_short_term','note_forget',
                                        'guard_forget','skip','block','reload_content','segment',
                                        'memory_add','memory_edit','memory_pin','memory_approve','memory_delete',
                                        'memory_clear','memory_reindex','clear_response_log'):
                            result=live.operator(action,value)
                            if action.startswith('memory_') or action=='clear_response_log':
                                self.json_response(dict(ok=True,result=result));return
                            if action in ('pause','mute','stop_speech','brb'):
                                cancel=getattr(owner.ui,'cancel',None)
                                if cancel is not None:cancel.set()
                                owner.set_subtitle('')
                                owner.ui.emit('avatar_stop','')
                        else:raise ValueError('Thao tác LIVE không hợp lệ')
                        self.json_response(dict(ok=True,**live.snapshot(),outputs=owner.outputs.snapshot()))
                    except (ValueError,TypeError,OSError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if path=='/api/appearance':
                    try:
                        size=int(self.headers.get('Content-Length','0'))
                        if not 0<size<=1024:raise ValueError('Cài đặt quá dài')
                        value=json.loads(self.rfile.read(size))
                        if not isinstance(value,dict) or value.get('theme') not in THEMES:raise ValueError('Theme không hợp lệ')
                        owner.appearance.save(value['theme']);self.json_response(dict(ok=True))
                    except (ValueError,OSError,TypeError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if path=='/api/view-settings':
                    try:
                        size=int(self.headers.get('Content-Length','0'))
                        if not 0<size<=4096:raise ValueError('Cài đặt quá dài')
                        value=json.loads(self.rfile.read(size))
                        if not isinstance(value,dict) or not isinstance(value.get('focusMode'),bool) or not isinstance(value.get('menuHidden'),bool) or value.get('camera') not in ('full','portrait'):raise ValueError('Cài đặt góc nhìn không hợp lệ')
                        prefs={key:value[key] for key in ('focusMode','menuHidden','camera')}
                        with owner.lock:
                            owner.view_path.parent.mkdir(parents=True,exist_ok=True)
                            temp=owner.view_path.with_suffix('.tmp');temp.write_text(json.dumps(prefs),encoding='utf-8');temp.replace(owner.view_path);owner.view_settings=prefs
                        self.json_response(dict(ok=True))
                    except (ValueError,OSError,TypeError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if path=='/api/converted-motion':
                    try:
                        size=int(self.headers.get('Content-Length','0'))
                        if not 0<size<=50*1024*1024:raise ValueError('Dữ liệu tối đa 50 MB')
                        data=self.rfile.read(size);validate_motion(data)
                        name=converted_motion_name(parse_qs(urlsplit(self.path).query).get('name',['Mixamo'])[0])
                        owner.converted.mkdir(parents=True,exist_ok=True)
                        target=owner.converted/(name+'.vrma');temp=target.with_suffix('.tmp')
                        temp.write_bytes(data);temp.replace(target)
                        self.json_response(dict(ok=True,file=str(target),folder=str(owner.converted)))
                    except (ValueError,OSError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if path in ('/api/animation-settings','/api/idle','/api/idle-delete','/api/rest','/api/rest-clear'):
                    try:
                        size=int(self.headers.get('Content-Length','0'))
                        if not 0<size<=50*1024*1024:raise ValueError('Dữ liệu tối đa 50 MB')
                        data=self.rfile.read(size)
                        if path in ('/api/idle','/api/rest'):
                            name=parse_qs(urlsplit(self.path).query).get('name',['Idle'])[0]
                            owner.idles.root.parent.mkdir(parents=True,exist_ok=True)
                            with tempfile.NamedTemporaryFile(suffix='.vrma',delete=False,dir=owner.idles.root.parent) as temp:temp.write(data);source=Path(temp.name)
                            try:
                                store=owner.rest if path=='/api/rest' else owner.idles
                                old=store.snapshot()
                                store.put(name[:60],str(source),action_id=old[0]['id'] if path=='/api/rest' and old else None)
                            finally:source.unlink(missing_ok=True)
                        elif path=='/api/idle-delete':owner.idles.delete(json.loads(data)['id'])
                        elif path=='/api/rest-clear':
                            for row in owner.rest.snapshot():owner.rest.delete(row['id'])
                        else:
                            import math
                            value=json.loads(data);prefs={}
                            for key,low,high in [('idle_interval',1,600),('lip_delay',0,500),('lip_gate',0,.1),('lip_smoothing',5,60),('gain',1,12)]:
                                number=float(value[key])
                                if not math.isfinite(number) or not low<=number<=high:raise ValueError(f'{key}: {low}–{high}')
                                prefs[key]=number
                            reactions=value.get('reactions',owner.preferences.get('reactions',True))
                            if not isinstance(reactions,bool):raise ValueError('reactions cần là true hoặc false')
                            prefs['reactions']=reactions
                            prefs.update(sway_preferences(value,owner.preferences))
                            with owner.lock:
                                owner.preference_path.parent.mkdir(parents=True,exist_ok=True)
                                temp=owner.preference_path.with_suffix('.tmp');temp.write_text(json.dumps(prefs),encoding='utf-8');temp.replace(owner.preference_path);owner.preferences=prefs
                        self.json_response(dict(ok=True))
                    except (ValueError,OSError,KeyError,TypeError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if self.path=='/api/stop':
                    owner.ui.emit('avatar_stop','')
                    self.json_response(dict(ok=True)); return
                if self.path=='/api/open-dialog':
                    try:
                        size=int(self.headers.get('Content-Length','0'))
                        name=json.loads(self.rfile.read(size)).get('name') if 0<size<=256 else None
                        if name not in ('voice','chat','interaction','context','actions','logs','studio','stage'):raise ValueError('Hộp thoại không hợp lệ')
                        if name=='studio':owner.open()
                        elif name=='stage':owner.open_stage()
                        else:owner.ui.emit('open_dialog',name)
                        self.json_response(dict(ok=True))
                    except (ValueError,TypeError) as error:self.json_response(dict(error=str(error)),400)
                    return
                if self.path=='/api/open-actions':
                    owner.ui.emit('open_action_settings','')
                    self.json_response(dict(ok=True));return
                if self.path!='/api/model': self.send_error(404); return
                try:
                    size=int(self.headers.get('Content-Length','0'))
                    if not 0<size<=MAX_MODEL: raise ValueError('Model tối đa 100 MB')
                    data=self.rfile.read(size)
                    validate_vrm(data)
                    with owner.lock:
                        owner.model.parent.mkdir(parents=True,exist_ok=True)
                        temp=owner.model.with_suffix('.tmp')
                        temp.write_bytes(data)
                        temp.replace(owner.model)
                    self.json_response(dict(ok=True))
                except (ValueError,OSError) as error:
                    self.json_response(dict(error=str(error)),400)
        port=int(os.getenv('VTUBER_AVATAR_PORT','0'))
        self.closed=False
        self.http=ThreadingHTTPServer(('127.0.0.1',port),Handler)
        self.http.daemon_threads=True
        threading.Thread(target=self.http.serve_forever,kwargs=dict(poll_interval=.1),daemon=True).start()
    def publish(self,audio,status,phase=None):
        if phase is not None and phase not in INTERACTION_PHASES:raise ValueError('Interaction phase không hợp lệ')
        with self.lock:
            self.state=dict(audio=audio,status=status)
            if phase is not None:
                self.phase_explicit=True
                self._phase(phase)
            elif not self.phase_explicit:self._phase(infer_phase(audio,status))
    def _phase(self,phase,force=False):
        if phase!=self.phase or force:
            self.phase=phase;self.phase_sequence+=1;self.phase_at=time.time()
    def set_phase(self,phase):
        """Called by the UI event consumer; never accesses Tk from HTTP threads."""
        if phase not in INTERACTION_PHASES:raise ValueError('Interaction phase không hợp lệ')
        with self.lock:
            self.phase_explicit=True
            self._phase(phase,force=phase in ('success','error'))
    def dispatch(self,row):
        if row.get('id') and not row.get('url') and not self.action_settings.file(row['id']):return
        with self.lock:
            self.sequence+=1
            self.events.append(dict(seq=self.sequence,id=row.get('id'),name=row['name'],emotion=row['emotion'],version=row.get('file',''),time=time.time(),
                                    loop=float(row.get('loop') or 0),url=row.get('url')))  # loop > 0: repeat the clip that many seconds (song gifts)
            self.events=self.events[-32:]
        self.outputs.expression(row['emotion'])
    @staticmethod
    def gift_target(live):
        """Where a test gift from the Avatar 3D menu lands: the LIVE on air, the simulation, or
        a new simulation (nothing connected)."""
        with live.lock:
            if live.status=='connected':return dict(target='live' if live.source=='tiktok' else 'simulation')
            return dict(target='busy' if live.status=='connecting' else 'offline')

    def cancel_actions(self):
        with self.lock:
            self.epoch+=1
            self.events=[]
        self.outputs.expression('neutral')
    def finish_speech(self):
        with self.lock:
            self.speech_end+=1
            self.speech_end_sequence=self.sequence
    def set_speech_comment(self, comment):
        with self.lock:
            if comment!=self.speech_comment:self.speech_comment_fade=False
            self.speech_comment=comment

    def fade_speech_comment(self):
        with self.lock:
            if self.speech_comment:self.speech_comment_fade=True

    def set_subtitle(self,text):
        with self.lock:
            self.subtitle=text
        if not text:
            self.outputs.expression('neutral')
    def open(self,live=False):
        if live:
            return self.open_control()
        webbrowser.open(f'http://127.0.0.1:{self.http.server_port}/#{self.token}')
    def open_control(self):
        webbrowser.open(f'http://127.0.0.1:{self.http.server_port}/control.html#{self.token}')
    def open_stage(self):
        """Open the stage as a chrome-less 9:16 app window (Edge --app), else the default browser."""
        url=f'http://127.0.0.1:{self.http.server_port}/stage.html#{self.token}'
        edge=find_edge()
        if edge:
            import subprocess
            profile=self.root/'data/stage-browser-profile'
            try:
                subprocess.Popen([str(edge),f'--app={url}','--window-size=540,960',f'--user-data-dir={profile}',
                                  '--no-first-run','--autoplay-policy=no-user-gesture-required'])
                return
            except OSError:
                pass
        webbrowser.open(url)
    def open_simulator(self):
        webbrowser.open(f'http://127.0.0.1:{self.http.server_port}/simulator.html#{self.token}')
    def open_gifts(self):
        webbrowser.open(f'http://127.0.0.1:{self.http.server_port}/gifts.html#{self.token}')
    def close(self):
        self.closed=True
        self.http.shutdown()
        self.http.server_close()
        self.outputs.close()

def find_edge():
    import os
    for base in (os.environ.get('PROGRAMFILES(X86)'),os.environ.get('PROGRAMFILES'),os.environ.get('LOCALAPPDATA')):
        if base:
            path=Path(base)/'Microsoft/Edge/Application/msedge.exe'
            if path.is_file():return path
    return None

def open_stage(ui):
    if not getattr(ui,'avatar_server',None):
        ui.avatar_server=AvatarServer(ui)
    ui.avatar_server.open_stage()

def open_avatar(ui,live=False):
    if not getattr(ui,'avatar_server',None):
        ui.avatar_server=AvatarServer(ui)
    ui.avatar_server.open(live=live)
