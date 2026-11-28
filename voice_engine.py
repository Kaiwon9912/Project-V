"""ZeroTTS adapter and validated, persistent settings."""
import json
import math
import threading
from pathlib import Path
from types import SimpleNamespace
import numpy as np
from eleven_voice import VOICE_OPTIONS

# name: default, minimum, maximum, integer, Vietnamese help
PARAMS = {
 'cfg_scale': (1., 0., 5., False, 'Độ bám giọng; trên 1 tăng chi phí tính toán'),
 'text_temperature': (1., .01, 2., False, 'Độ ngẫu nhiên token văn bản'),
 'text_topk': (50, 0, 1000, True, 'Top-k văn bản (0 = không lọc)'),
 'audio_temperature': (.8, .01, 2., False, 'Độ ngẫu nhiên âm thanh'),
 'audio_topk': (25, 0, 1000, True, 'Top-k âm thanh (0 = không lọc)'),
 'audio_topp': (.95, .01, 1., False, 'Top-p âm thanh'),
 'audio_repetition_penalty': (1.2, 1., 3., False, 'Phạt lặp âm thanh'),
 'min_frames': (4, 1, 1500, True, 'Số frame tối thiểu'),
 'max_frames': (1500, 1, 3000, True, 'Giới hạn frame mỗi đoạn'),
 'eoa_extra_frames': (1, 0, 30, True, 'Frame giữ thêm cuối câu'),
 'first_chunk_frames': (1, 1, 64, True, 'Kích thước gói âm đầu'),
 'max_chunk_frames': (16, 1, 128, True, 'Kích thước gói tối đa'),
 'max_chunk_sec': (15., 1., 30., False, 'Độ dài đoạn văn bản ước tính (giây)'),
}
DEFAULTS = dict({k:v[0] for k,v in PARAMS.items()}, voice='maichi', seed='',
                normalize_text=True, streaming=True, segment_text=True, packs=[], device='cpu')
DEFAULTS.update(provider='zerotts', eleven_key='', eleven_voice_id='',
                eleven_model_id='eleven_flash_v2_5', eleven_language='',
                eleven_seed='', eleven_normalization='auto', eleven_override=True,
                eleven_speaker_boost=True)
DEFAULTS.update({'eleven_' + key: option[0] for key, option in VOICE_OPTIONS.items()})

class VoiceSettings:
    def __init__(self, path):
        self.path = Path(path)
        self.lock = threading.Lock()
        self.value = dict(DEFAULTS)
        if self.path.exists():
            self.value = self.validate(json.loads(self.path.read_text(encoding='utf-8')))
    def snapshot(self):
        with self.lock:
            return dict(self.value)
    @staticmethod
    def validate(data):
        value = dict(DEFAULTS, **{k:v for k,v in data.items() if k in DEFAULTS})
        if value['provider'] not in ('zerotts', 'elevenlabs'):
            raise ValueError('Chọn ZeroTTS hoặc ElevenLabs.')
        for field in ('key', 'voice_id', 'model_id', 'language'):
            key = 'eleven_' + field
            value[key] = str(value[key]).strip()
        if value['provider'] == 'elevenlabs' and not all(
            value['eleven_' + field] for field in ('key', 'voice_id', 'model_id')
        ):
            raise ValueError('ElevenLabs cần API key, Voice ID và Model ID.')
        language = value['eleven_language']
        if language and (len(language) != 2 or not language.isascii() or not language.isalpha()):
            raise ValueError('Nhập mã ngôn ngữ gồm hai chữ cái, ví dụ vi, hoặc để trống.')
        value['eleven_language'] = language.lower()
        if value['eleven_normalization'] not in ('auto', 'on', 'off'):
            raise ValueError('Chuẩn hóa ElevenLabs cần là auto, on hoặc off.')
        seed = str(value['eleven_seed']).strip()
        if seed and (not seed.isascii() or not seed.isdecimal() or int(seed) >= 2**32):
            raise ValueError('Seed ElevenLabs cần trong khoảng 0 đến 4294967295.')
        value['eleven_seed'] = int(seed) if seed else ''
        for name, (_, low, high, _) in VOICE_OPTIONS.items():
            key = 'eleven_' + name
            value[key] = float(value[key])
            if not low <= value[key] <= high:
                raise ValueError(f'ElevenLabs {name}: cần {low} đến {high}.')
        for key in ('eleven_override', 'eleven_speaker_boost'):
            if not isinstance(value[key], bool):
                raise ValueError(f'{key} cần là bật/tắt.')
        if value['device'] not in ('cpu', 'cuda'):
            raise ValueError('Thiết bị phải là cpu hoặc cuda')
        for key, (_, low, high, integer, _) in PARAMS.items():
            number = float(value[key])
            if not math.isfinite(number) or not low <= number <= high or (integer and not number.is_integer()):
                raise ValueError(f'{key}: cần {low} đến {high}' + (' (số nguyên)' if integer else ''))
            value[key] = int(number) if integer else number
        if value['min_frames'] > value['max_frames']:
            raise ValueError('min_frames phải nhỏ hơn hoặc bằng max_frames')
        if value['first_chunk_frames'] > value['max_chunk_frames']:
            raise ValueError('first_chunk_frames phải nhỏ hơn hoặc bằng max_chunk_frames')
        if str(value['seed']).strip():
            value['seed'] = int(value['seed'])
            if not 0 <= value['seed'] < 2**32:
                raise ValueError('Seed cần trong khoảng 0 đến 4294967295')
        else:
            value['seed'] = ''
        if not isinstance(value['voice'], str) or not isinstance(value['packs'], list):
            raise ValueError('Cấu hình voice không hợp lệ')
        return value
    def save(self, data):
        value = self.validate(data)
        with self.lock:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix('.tmp')
            temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
            temporary.replace(self.path)
            self.value = value

class ZeroVoice:
    def __init__(self, root, settings):
        from zerotts import ZeroTTS
        self.settings = settings
        import onnxruntime as ort
        self.requested_device = settings.snapshot()['device']
        self.warning = ''
        providers = ['CPUExecutionProvider']
        if self.requested_device == 'cuda':
            if hasattr(ort, 'preload_dlls'):
                ort.preload_dlls()
            if 'CUDAExecutionProvider' in ort.get_available_providers():
                providers.insert(0, 'CUDAExecutionProvider')
            else:
                self.warning = 'GPU chưa sẵn sàng; đang dùng CPU. Cần ONNX Runtime GPU và CUDA/cuDNN tương thích.'
        source = str(Path(root)/'models/zerotts')
        try:
            self.engine = ZeroTTS.from_pretrained(source, providers=providers)
        except Exception:
            if self.requested_device != 'cuda':
                raise
            self.engine = ZeroTTS.from_pretrained(source, providers=['CPUExecutionProvider'])
            self.warning = 'Nạp ZeroTTS trên GPU thất bại; đang dùng CPU.'
        active = self.engine.prefix_step_sess.get_providers()
        self.active_device = 'cuda' if 'CUDAExecutionProvider' in active else 'cpu'
        if self.requested_device == 'cuda' and self.active_device != 'cuda' and not self.warning:
            self.warning = 'CUDA không khởi tạo được; đang dùng CPU.'
        for path in settings.snapshot()['packs']:
            # Installed ZIP voices are discovered automatically on later runs.
            # Only in-place directories must be registered again.
            if Path(path).is_dir():
                self.engine.add_voices(path)
    def names(self):
        return self.engine.list_voices()
    def import_pack(self, path):
        # Directories are used in place; downloaded ZIPs are installed locally by ZeroTTS.
        names = self.engine.add_voices(path)
        value = self.settings.snapshot()
        if Path(path).is_dir() and path not in value['packs']:
            value['packs'] = value['packs'] + [path]
        if names:
            value['voice'] = names[0]
        self.settings.save(value)
        return names
    def synthesize(self, text):
        from zerotts import normalize_vi_text
        from zerotts.chunking import chunk_text, normalize_punctuation, clean_segment_punctuation
        value = self.settings.snapshot() # Changes apply at the next spoken segment.
        if value['seed'] != '':
            np.random.seed(value['seed'])
        if value['normalize_text']:
            text = normalize_vi_text(text)
        segments = ([clean_segment_punctuation(s) for s in chunk_text(
            normalize_punctuation(text), max_chunk_sec=value['max_chunk_sec'])]
            if value['segment_text'] else [text])
        kwargs = {key:value[key] for key in PARAMS if key != 'max_chunk_sec'}
        kwargs['voice'] = value['voice'] or None
        for segment in segments:
            if not segment.strip():
                continue
            if value['streaming']:
                audio = self.engine.synthesize_stream(segment, **kwargs)
            else:
                args = {k:v for k,v in kwargs.items() if k not in ('first_chunk_frames','max_chunk_frames')}
                audio = [self.engine.synthesize(segment, **args)]
            for samples in audio:
                samples = np.asarray(samples, dtype=np.float32).reshape(-1)
                if samples.size:
                    yield SimpleNamespace(audio_float_array=samples, sample_rate=self.engine.sample_rate)
