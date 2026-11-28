"""Saved conversation preferences and GGUF import through the local Ollama API."""
import hashlib
import json
import os
from pathlib import Path
import threading

ROOT = Path(__file__).resolve().parent
MODEL_DIR = ROOT/'models/llama'

class ChatSettings:
    def __init__(self, path):
        self.path=Path(path)
        self.lock=threading.Lock()
        self.value=dict(role='', style='', source='ollama', model=os.getenv('OLLAMA_MODEL','gemma4:e4b'), local_path='')
        if self.path.exists():
            self.value=self.validate(dict(self.value,**json.loads(self.path.read_text(encoding='utf-8'))))
    def snapshot(self):
        with self.lock:
            return dict(self.value)
    @staticmethod
    def validate(value):
        data={k:str(value.get(k,'')).strip() for k in ('role','style','source','model','local_path')}
        if data['source'] not in ('ollama','local'):
            raise ValueError('Nguồn model không hợp lệ')
        if data['source']=='ollama' and not data['model']:
            raise ValueError('Chọn model Ollama')
        if data['source']=='local':
            path=Path(data['local_path']).resolve()
            if not path.is_relative_to(MODEL_DIR.resolve()) or path.suffix.lower()!='.gguf' or not path.is_file():
                raise ValueError(f'Chọn tệp GGUF trong {MODEL_DIR}')
            data['local_path']=str(path)
        return data
    def save(self,value):
        data=self.validate(value)
        with self.lock:
            self.path.parent.mkdir(parents=True,exist_ok=True)
            temp=self.path.with_suffix('.tmp')
            temp.write_text(json.dumps(data,ensure_ascii=False,indent=2),encoding='utf-8')
            temp.replace(self.path)
            self.value=data


def system_prompt(base, settings):
    result=base
    if settings['role']:
        result+='\nVai trò do người dùng chọn:\n'+settings['role']
    if settings['style']:
        result+='\nCách trò chuyện do người dùng chọn:\n'+settings['style']
    return result

class ModelResolver:
    def __init__(self):
        self.cache={}
    def resolve(self,client,settings,progress=lambda message:None):
        if settings['source']=='ollama':
            return settings['model']
        settings=ChatSettings.validate(settings)
        path=Path(settings['local_path'])
        stat=path.stat()
        key=f'{path}:{stat.st_size}:{stat.st_mtime_ns}'
        name='linh-local-'+hashlib.sha256(key.encode()).hexdigest()[:16]+':latest'
        if key in self.cache:
            return self.cache[key]
        existing={m.model for m in client.list().models}
        if name not in existing:
            progress('Đang nhập GGUF vào Ollama; lần đầu có thể mất thời gian và dung lượng đĩa…')
            digest=client.create_blob(path)
            stream=client.create(model=name,files={path.name:digest},stream=True)
            success=False
            try:
                for event in stream:
                    status=event.get('status','')
                    progress('Nhập model: '+status)
                    success=status=='success'
            finally:
                stream.close()
            if not success:
                raise RuntimeError('Ollama chưa xác nhận nhập model thành công')
        self.cache[key]=name
        return name
