import tempfile
import unittest
import json
from pathlib import Path
from unittest.mock import Mock, patch
import httpx
import numpy as np
from eleven_voice import ElevenVoice, catalog
from voice_engine import VoiceSettings, ZeroVoice, DEFAULTS, PARAMS

class SettingsTests(unittest.TestCase):

    def test_elevenlabs_configuration_and_pcm_stream(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            settings = VoiceSettings(Path(folder) / 'voice.json')
            settings.save(dict(settings.snapshot(), provider='elevenlabs', eleven_key='protected',
                               eleven_voice_id='test-voice', eleven_language='VI', eleven_seed='42',
                               eleven_speed=1.1))
            settings = VoiceSettings(settings.path)
            self.assertEqual(settings.snapshot()['provider'], 'elevenlabs')

            def stream(request):
                self.assertEqual(request.headers['xi-api-key'], 'test-key')
                self.assertEqual(request.url.path, '/v1/text-to-speech/test-voice/stream')
                self.assertEqual(request.url.params['output_format'], 'pcm_24000')
                data = json.loads(request.content)
                self.assertEqual(data['text'], 'Xin chào')
                self.assertEqual(data['language_code'], 'vi')
                self.assertEqual(data['seed'], 42)
                self.assertEqual(data['voice_settings']['speed'], 1.1)
                return httpx.Response(200, content=np.array([-32768, 16384], dtype='<i2').tobytes())

            client = httpx.Client(transport=httpx.MockTransport(stream), base_url='https://api.elevenlabs.io',
                                  headers={'xi-api-key': 'test-key'})
            with patch('eleven_voice.open_key', return_value='test-key') as decrypt, patch(
                'eleven_voice._client', return_value=client
            ):
                chunk, = ElevenVoice(settings).synthesize('Xin chào')
            decrypt.assert_called_once_with('protected')
            self.assertEqual(chunk.sample_rate, 24000)
            np.testing.assert_array_equal(chunk.audio_float_array, [-1, .5])

    def test_elevenlabs_catalog_paginates_and_filters_non_tts_models(self):
        def route(request):
            if request.url.path == '/v1/models':
                return httpx.Response(200, json=[{'model_id': 'tts', 'can_do_text_to_speech': True},
                                                {'model_id': 'other', 'can_do_text_to_speech': False}])
            if request.url.params.get('next_page_token') == 'next':
                return httpx.Response(200, json={'voices': [{'voice_id': 'second'}]})
            return httpx.Response(200, json={'voices': [{'voice_id': 'first'}], 'next_page_token': 'next'})

        client = httpx.Client(transport=httpx.MockTransport(route), base_url='https://api.elevenlabs.io')
        with patch('eleven_voice._client', return_value=client):
            voices, models = catalog('test-key')
        self.assertEqual([voice['voice_id'] for voice in voices], ['first', 'second'])
        self.assertEqual([model['model_id'] for model in models], ['tts'])

    def test_roundtrip_and_validation(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            path=Path(folder)/'voice.json'
            settings=VoiceSettings(path)
            data=settings.snapshot()
            data.update(voice='hamy', seed='42', cfg_scale=1.5)
            data['device'] = 'cuda'
            settings.save(data)
            self.assertEqual(VoiceSettings(path).snapshot()['voice'], 'hamy')
            self.assertEqual(VoiceSettings(path).snapshot()['seed'], 42)
            self.assertEqual(VoiceSettings(path).snapshot()['device'], 'cuda')
            for bad in (dict(min_frames=20,max_frames=10),dict(audio_topp=float('nan')),dict(first_chunk_frames=20,max_chunk_frames=4)):
                with self.assertRaises(ValueError):
                    settings.save(dict(data, **bad))
            with self.assertRaises(ValueError):
                settings.save(dict(data, device='invalid'))

    def test_gpu_unavailable_falls_back_and_keeps_preference(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            settings=VoiceSettings(Path(folder)/'voice.json')
            settings.save(dict(settings.snapshot(),device='cuda'))
            model=Mock()
            model.prefix_step_sess.get_providers.return_value=['CPUExecutionProvider']
            with patch('onnxruntime.get_available_providers',return_value=['CPUExecutionProvider']), patch('onnxruntime.preload_dlls'), patch('zerotts.ZeroTTS.from_pretrained',return_value=model) as load:
                voice=ZeroVoice(Path.cwd(),settings)
            self.assertEqual(voice.active_device,'cpu')
            self.assertTrue(voice.warning)
            self.assertEqual(VoiceSettings(settings.path).snapshot()['device'],'cuda')
            self.assertEqual(load.call_args.kwargs['providers'],['CPUExecutionProvider'])
    def test_api_forwarding_and_non_streaming(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            adapter=ZeroVoice.__new__(ZeroVoice)
            adapter.settings=VoiceSettings(Path(folder)/'voice.json')
            adapter.engine=Mock(sample_rate=48000)
            adapter.engine.synthesize_stream.return_value=iter([np.zeros((1, 800))])
            chunks=list(adapter.synthesize('Xin chào.'))
            kwargs=adapter.engine.synthesize_stream.call_args.kwargs
            self.assertEqual(set(kwargs), (set(PARAMS)-{'max_chunk_sec'})|{'voice'})
            self.assertEqual(chunks[0].audio_float_array.shape,(800,))
            adapter.settings.save(dict(DEFAULTS,streaming=False))
            adapter.engine.synthesize.return_value=np.zeros((1,800))
            list(adapter.synthesize('Xin chào.'))
            self.assertNotIn('first_chunk_frames',adapter.engine.synthesize.call_args.kwargs)

if __name__=='__main__':
    unittest.main()


