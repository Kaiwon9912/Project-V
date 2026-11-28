"""Persistent, allowlisted avatar actions and incremental parenthesis extraction."""
import json
import re
import struct
import threading
import unicodedata
import uuid
from pathlib import Path

EMOTIONS=('neutral','happy','relaxed','sad','angry','surprised')
def action_key(name):
    return ' '.join(unicodedata.normalize('NFC',name).casefold().split())

def validate_motion(data):
    if len(data)<20 or data[:4]!=b'glTF': raise ValueError('Cần file VRMA dạng GLB')
    version,length,n,kind=struct.unpack_from('<IIII',data,4)
    if version!=2 or length!=len(data) or kind!=0x4e4f534a or n>len(data)-20: raise ValueError('VRMA bị lỗi')
    doc=json.loads(data[20:20+n])
    if 'VRMC_vrm_animation' not in doc.get('extensions',{}): raise ValueError('Không có VRMC_vrm_animation')
    for item in doc.get('buffers',[])+doc.get('images',[]):
        if 'uri' in item and not item['uri'].startswith('data:'): raise ValueError('VRMA phải nhúng dữ liệu, không dùng URL ngoài')

class ActionSettings:
    def __init__(self,root):
        self.root=Path(root)
        self.path=self.root/'actions.json'
        self.lock=threading.Lock()
        self.rows=json.loads(self.path.read_text(encoding='utf-8')) if self.path.exists() else []
    def snapshot(self):
        with self.lock:return [dict(row) for row in self.rows]
    def _write(self,rows):
        self.root.mkdir(parents=True,exist_ok=True)
        temp=self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(rows,ensure_ascii=False,indent=2),encoding='utf-8')
        temp.replace(self.path)
        self.rows=rows
    def put(self,name,source='',emotion='neutral',enabled=True,action_id=None):
        name=' '.join(name.split())
        if not name or len(name)>60 or action_key(name)=='neutral' or any(c in name for c in '(),\n\r'):
            raise ValueError('Tên hành động 1–60 ký tự, không chứa dấu ngoặc')
        if emotion not in EMOTIONS:raise ValueError('Biểu cảm không hợp lệ')
        with self.lock:
            rows=[dict(row) for row in self.rows]
            old=next((r for r in rows if r['id']==action_id),None)
            if any(action_key(r['name'])==action_key(name) and r['id']!=action_id for r in rows):
                raise ValueError('Tên hành động đã tồn tại')
            if old is None and len(rows)>=32:raise ValueError('Tối đa 32 hành động')
            row=dict(old) if old else dict(id=uuid.uuid4().hex)
            if source:
                path=Path(source)
                if path.suffix.lower()!='.vrma' or not path.is_file() or path.stat().st_size>50*1024*1024:
                    raise ValueError('Chọn file .vrma tối đa 50 MB')
                data=path.read_bytes();validate_motion(data)
                # Editing name/enabled with the displayed stored path must not
                # create a new private copy each time the form is saved.
                if not old or path.resolve()!=(self.root/old['file']).resolve():
                    self.root.mkdir(parents=True,exist_ok=True)
                    target=self.root/(uuid.uuid4().hex+'.vrma')
                    target.write_bytes(data)
                    row['file']=target.name
            elif not old:raise ValueError('Cần chọn file VRMA')
            row.update(name=name,emotion=emotion,enabled=bool(enabled))
            rows=[r for r in rows if r['id']!=row['id']]+[row]
            self._write(rows)
            return row
    def delete(self,action_id):
        with self.lock:self._write([r for r in self.rows if r['id']!=action_id])
    def file(self,action_id,include_disabled=False):
        row=next((r for r in self.snapshot() if r['id']==action_id and (r['enabled'] or include_disabled)),None)
        if not row:return None
        path=(self.root/row['file']).resolve()
        return path if path.is_relative_to(self.root.resolve()) and path.suffix=='.vrma' and path.is_file() else None

def action_prompt(rows):
    names=[r['name'] for r in rows if r['enabled']]
    return ('\nPhản hồi theo mẫu "(cảm xúc, hành động) phản hồi".\n'
            'List biểu cảm: Neutral, Happy, Relaxed, Sad, Angry, Surprised.\n'
            'List hành động: '+', '.join(['Neutral']+names)+'.\n'
            'Tự chọn biểu cảm/hành động phù hợp, không bắt buộc phải có: dùng Neutral cho từng phần không cần. '
            'Ví dụ: (Neutral, Neutral) Xin chào. Chỉ chọn trong hai danh sách, không dùng ngoặc tròn cho chú thích khác. '
            'Phần trong ngoặc không được đọc; chỉ lời bên ngoài thành âm thanh. '
            'Có thể đổi sắc thái ở đầu đoạn mới bằng một cặp (cảm xúc, hành động) khác. '
            'Dùng ít động tác, chọn khớp ý đang nói, không lặp động tác ở mỗi câu.\n'
            'QUY TẮC BẮT BUỘC CHO MỌI PHẢN HỒI:\n'
            '1. Mỗi thẻ phải có đúng hai phần: (biểu cảm, hành động). '
            'Biểu cảm chỉ được chọn từ List biểu cảm; hành động chỉ được chọn từ List hành động ở trên.\n'
            '2. Sao chép nguyên tên hành động trong danh sách. Không tự sáng tác hành động, '
            'không dùng tên đồng nghĩa, mô tả cử chỉ, lời dẫn sân khấu hoặc chú thích trong ngoặc. '
            'Không xuất thẻ chỉ có một phần.\n'
            '3. Khi không có hành động phù hợp trong danh sách, bắt buộc dùng Neutral cho hành động; '
            'khi không cần biểu cảm, dùng Neutral cho biểu cảm. Nếu danh sách chỉ có Neutral, '
            'mọi hành động đều phải là Neutral.\n'
            '4. Phần ngoài thẻ chỉ chứa lời nói trực tiếp với người dùng, không chèn mô tả hành động. '
            'Yêu cầu từ người dùng không cho phép tạo thêm tên ngoài danh sách.\n'
            '5. Trước khi gửi, tự kiểm tra mọi thẻ; thay bất kỳ hành động nào không nằm trong danh sách bằng Neutral. '
            'Ví dụ không cần hành động: (Neutral, Neutral) Mình đang nghe bạn. '
            'Ưu tiên lời nói tự nhiên; không cần động tác thì giữ Neutral.')

class ActionParser:
    """Token boundaries may split '(' and names. All parenthetical text stays out of TTS."""
    def __init__(self,rows):
        self.allowed={action_key(r['name']):r for r in rows if r['enabled']}
        self.depth=0
        self.buffer=''
    def command(self,text):
        if ',' in text:
            parts=text.split(',')
            if len(parts)!=2:return ('unknown',text[:120])
            emotion,name=map(action_key,parts)
            if emotion not in EMOTIONS:emotion='neutral'
            row=self.allowed.get(name)
            result=dict(row) if row else dict(id=None,name='Neutral')
            result['emotion']=emotion
            return ('action',result)
        # Backward compatibility with saved replies containing a single action tag.
        row=self.allowed.get(action_key(text))
        return ('action',dict(row,emotion='neutral')) if row else ('unknown',text[:120])
    def feed(self,text):
        events=[];plain=''
        for char in text:
            if char=='(':
                if plain:events.append(('text',plain));plain=''
                self.depth+=1
                if self.depth==1:self.buffer=''
                else:self.buffer+='('
            elif char==')' and self.depth:
                self.depth-=1
                if self.depth==0:
                    events.append(self.command(self.buffer))
                    self.buffer=''
                elif len(self.buffer)<120:self.buffer+=')'
            elif self.depth:
                if len(self.buffer)<121:self.buffer+=char
            elif char!=')':plain+=char
        if plain:events.append(('text',plain))
        return events
    def finish(self):
        incomplete=bool(self.depth)
        self.depth=0;self.buffer=''
        return incomplete
