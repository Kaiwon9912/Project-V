"""ElevenLabs TTS and Windows user-scoped API key protection."""
import base64
import ctypes
from ctypes import wintypes
from types import SimpleNamespace
from urllib.parse import quote

import httpx
import numpy as np


VOICE_OPTIONS = {
    'stability': (.5, 0, 1, 'Độ ổn định'),
    'similarity_boost': (.75, 0, 1, 'Độ giống giọng gốc'),
    'style': (0, 0, 1, 'Mức nhấn phong cách'),
    'speed': (1, .7, 1.2, 'Tốc độ'),
    'clone_strength': (0, 0, 1, 'Độ bám bản thu clone chuyên nghiệp (v4)'),
}


def _protect(data, decrypt=False):
    class Blob(ctypes.Structure):
        _fields_ = [('size', wintypes.DWORD), ('data', ctypes.c_void_p)]

    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data), ctypes.addressof(buffer))
    result = Blob()
    crypt = ctypes.WinDLL('crypt32', use_last_error=True)
    operation = crypt.CryptUnprotectData if decrypt else crypt.CryptProtectData
    if not operation(ctypes.byref(source), None, None, None, None, 1, ctypes.byref(result)):
        raise ValueError('Windows không thể ' + ('mở khóa API key. Hãy nhập lại key.' if decrypt else 'lưu an toàn API key.'))
    try:
        return ctypes.string_at(result.data, result.size)
    finally:
        ctypes.windll.kernel32.LocalFree(ctypes.c_void_p(result.data))


def seal_key(key):
    return base64.b64encode(_protect(key.encode())).decode() if key else ''


def open_key(token):
    return _protect(base64.b64decode(token), decrypt=True).decode() if token else ''


def _client(key):
    if not key:
        raise ValueError('Nhập API key ElevenLabs.')
    return httpx.Client(base_url='https://api.elevenlabs.io', headers={'xi-api-key': key}, timeout=20)


def _check(response):
    if response.is_success:
        return
    status = response.status_code
    details = {
        401: 'Kiểm tra API key, quyền truy cập và hạn mức tài khoản.',
        403: 'API key hoặc gói dịch vụ thiếu quyền cho thao tác này.',
        404: 'Kiểm tra Voice ID hoặc Model ID.',
        429: 'Đã chạm giới hạn yêu cầu. Hãy thử lại sau.',
    }
    raise RuntimeError(f'ElevenLabs HTTP {status}. ' + details.get(status, 'Kiểm tra model, giọng và các tham số đã chọn.'))


def catalog(key):
    voices, token = [], None
    with _client(key) as client:
        while True:
            params = {'page_size': 100}
            if token:
                params['next_page_token'] = token
            response = client.get('/v2/voices', params=params)
            _check(response)
            page = response.json()
            voices.extend(page['voices'])
            next_token = page.get('next_page_token')
            if not next_token or next_token == token:
                break
            token = next_token
        response = client.get('/v1/models')
        _check(response)
        models = [model for model in response.json() if model.get('can_do_text_to_speech')]
    return voices, models


class ElevenVoice:
    active_device = 'cloud'
    warning = ''
    engine = SimpleNamespace(sample_rate=24000)

    def __init__(self, settings):
        self.settings = settings

    def names(self):
        return []

    def import_pack(self, path):
        raise ValueError('Chuyển sang ZeroTTS và mở lại ứng dụng để nhập voice pack.')

    def synthesize(self, text):
        config = self.settings.snapshot()
        key = open_key(config['eleven_key'])
        voice_id = quote(config['eleven_voice_id'], safe='')
        if not voice_id:
            raise ValueError('Nhập Voice ID ElevenLabs.')
        model = config['eleven_model_id']
        payload = {'text': text, 'model_id': model}
        if config['eleven_language'] and model != 'eleven_multilingual_v2':
            payload['language_code'] = config['eleven_language']
        if config['eleven_seed'] != '':
            payload['seed'] = config['eleven_seed']
        payload['apply_text_normalization'] = config['eleven_normalization']
        if config['eleven_override']:
            options = {name: config['eleven_' + name] for name in VOICE_OPTIONS}
            options['use_speaker_boost'] = config['eleven_speaker_boost']
            if not model.startswith('eleven_v4'):
                options.pop('clone_strength')
            if model == 'eleven_v3':
                options = {'stability': min((0, .5, 1), key=lambda n: abs(n - options['stability']))}
            payload['voice_settings'] = options
        with _client(key) as client, client.stream(
            'POST', f'/v1/text-to-speech/{voice_id}/stream',
            params={'output_format': 'pcm_24000'}, json=payload,
        ) as response:
            _check(response)
            for chunk in response.iter_bytes(chunk_size=4800):
                if len(chunk) % 2:
                    raise RuntimeError('ElevenLabs trả về gói PCM không hợp lệ.')
                if chunk:
                    samples = np.frombuffer(chunk, dtype='<i2').astype(np.float32) / 32768
                    yield SimpleNamespace(audio_float_array=samples, sample_rate=self.engine.sample_rate)
