"""M10: speed and resource changes (report items 3, 4, 7, 8, 9)."""
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import numpy as np

import main
from live_actions import EmbedScreen, ScreenModel
from live_proactive import CachingVoice, voice_signature
from long_memory import Embedder
from tiktok_live import LiveComments


def plan_response(**extra):
    content = json.dumps(dict(action='SPEAK', spoken_text='Chào bạn nha.', emotion='happy',
                              addressed_event_ids=['e1'], move='answer'))
    return dict(message=dict(content=content), prompt_eval_count=900, prompt_eval_duration=450_000_000,
                eval_count=40, eval_duration=800_000_000, load_duration=5_000_000,
                total_duration=1_300_000_000, **extra)


class OllamaMetricsTests(unittest.TestCase):
    def test_metrics_from_dict_and_object(self):
        metrics = main.ollama_metrics(plan_response())
        self.assertEqual(metrics['prompt_tokens'], 900)
        self.assertEqual(metrics['output_tokens'], 40)
        self.assertEqual(metrics['prompt_eval_ms'], 450.0)
        self.assertEqual(metrics['eval_ms'], 800.0)
        self.assertEqual(metrics['eval_tok_s'], 50.0)
        self.assertEqual(metrics['prompt_tok_s'], 2000.0)
        # The ollama client returns an object, not a dict: the old code logged nothing for it.
        response = SimpleNamespace(prompt_eval_count=10, prompt_eval_duration=None, eval_count=None)
        self.assertEqual(main.ollama_metrics(response)['prompt_tokens'], 10)
        self.assertIsNone(main.ollama_metrics(response)['eval_ms'])

    def test_plan_carries_metrics_and_keep_alive(self):
        calls = []

        def chat(**kwargs):
            calls.append(kwargs)
            return plan_response()
        client = SimpleNamespace(chat=chat)
        with patch('main.CHAT_SETTINGS', SimpleNamespace(snapshot=lambda: dict(role='', style=''))), \
                patch('main.MODEL_RESOLVER', SimpleNamespace(resolve=lambda *_: 'test-model')), \
                patch('main.notify'):
            plan = main.plan_live_reply(client, None, {}, threading.Event(), context=dict(events=[dict(id='e1')]),
                                        preferences=dict(role='', style=''), background=True, with_move=True)
        self.assertEqual(tuple(plan), ('Chào bạn nha.', 'happy', 'answer'))
        self.assertEqual(plan.metrics['prompt_eval_ms'], 450.0)
        self.assertEqual(plan.metrics['llm_attempts'], 1)
        self.assertTrue(plan.metrics['plan_background'])
        self.assertEqual(calls[0]['keep_alive'], main.KEEP_ALIVE)

    def test_keep_alive_parsing(self):
        self.assertEqual(main._keep_alive('-1'), -1)
        self.assertEqual(main._keep_alive('15m'), '15m')
        self.assertEqual(main.KEEP_ALIVE, main._keep_alive(main.os.getenv('LINH_KEEP_ALIVE') or -1))


class FakeVoice:
    def __init__(self):
        self.settings = SimpleNamespace(snapshot=lambda: dict(self.value))
        self.value = dict(voice='hamy', cfg_scale=1.1, eleven_key='bí mật', streaming=True)
        self.calls = []

    def synthesize(self, text):
        self.calls.append(text)
        for part in (np.ones(100, dtype=np.float32), np.zeros(50, dtype=np.float32)):
            yield SimpleNamespace(audio_float_array=part, sample_rate=24000)


class CachingVoiceDiskTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)

    def test_fixed_line_is_synthesized_once_across_restarts(self):
        engine = FakeVoice()
        voice = CachingVoice(engine, folder=self.folder)
        voice.remember(['Miu không nói chuyện đó nha.'])
        played = list(voice.synthesize('Miu không nói chuyện đó nha.'))
        self.assertEqual(sum(len(c.audio_float_array) for c in played), 150)
        again = CachingVoice(engine, folder=self.folder)  # a new app start
        again.remember(['Miu không nói chuyện đó nha.'])
        replayed = list(again.synthesize('Miu không nói chuyện đó nha.'))
        self.assertEqual(engine.calls, ['Miu không nói chuyện đó nha.'])
        self.assertEqual(sum(len(c.audio_float_array) for c in replayed), 150)
        self.assertEqual(replayed[0].sample_rate, 24000)
        self.assertEqual(again.stats['disk'], 1)

    def test_other_voice_settings_do_not_reuse_audio(self):
        engine = FakeVoice()
        voice = CachingVoice(engine, folder=self.folder)
        self.assertEqual(voice.warm(['Câu mẫu.']), 1)
        engine.value['cfg_scale'] = 1.35
        self.assertEqual(voice.warm(['Câu mẫu.']), 1)
        self.assertEqual(len(engine.calls), 2)
        engine.value['streaming'] = False  # does not change the sound
        self.assertEqual(voice.warm(['Câu mẫu.']), 0)

    def test_signature_hides_the_api_key_and_warm_limit(self):
        engine = FakeVoice()
        signature = voice_signature(engine)
        engine.value['eleven_key'] = 'khác'
        self.assertEqual(voice_signature(engine), signature)
        voice = CachingVoice(engine, folder=self.folder)
        self.assertEqual(voice.warm(['Một.', 'Hai.', 'Ba.'], limit=2), 2)
        self.assertTrue(voice.cached('Một.'))
        self.assertFalse(voice.cached('Ba.'))

    def test_interrupted_line_is_not_kept(self):
        engine = FakeVoice()
        voice = CachingVoice(engine, folder=self.folder)
        voice.remember(['Câu bị ngắt.'])
        stream = voice.synthesize('Câu bị ngắt.')
        next(stream)
        stream.close()
        self.assertFalse(voice.cached('Câu bị ngắt.'))

    def test_template_lines(self):
        live = SimpleNamespace(settings=dict(character_name='Miu'),
                               director=SimpleNamespace(content=SimpleNamespace(
                                   get=lambda name: dict(politics=['Không bàn chính trị nha.']))))
        lines = main.template_lines(live)
        self.assertIn('Không bàn chính trị nha.', lines)
        self.assertIn(main.COMMENT_FALLBACKS[0].format(name='Miu'), lines)
        self.assertIn(main.GIFT_CLAIM_LINES[0], lines)
        self.assertFalse(any('{' in line for line in lines))


class EmbedderWaitTests(unittest.TestCase):
    def test_wait_records_no_decision(self):
        embedder = Embedder(lambda texts: [[1.0, 0.0] for _ in texts], deadline_ms=150)
        self.addCleanup(embedder.close)
        vector = embedder.wait('xin chào', 2)
        self.assertEqual(list(vector), [1.0, 0.0])
        self.assertEqual(embedder.stats['used'] + embedder.stats['fallback'], 0)
        self.assertNotIn('xin chào', embedder.decided)


def screen_model(dim=4):
    return ScreenModel('bge-m3', dict(w=[10.0] + [0.0] * (dim - 1), b=-5.0),
                       dict(w=[0.0, 10.0] + [0.0] * (dim - 2), b=-5.0))


class EmbedScreenTests(unittest.TestCase):
    def test_model_load_and_predict(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        path = Path(folder.name) / 'screen.json'
        path.write_text(json.dumps(dict(model='bge-m3', spam=dict(w=[1, 0], b=0), worth=dict(w=[0, 1], b=0))),
                        encoding='utf-8')
        model = ScreenModel.load(path)
        spam, worth = model.predict([1.0, 0.0])
        self.assertGreater(spam, .7)
        self.assertAlmostEqual(worth, .5)
        self.assertIsNone(ScreenModel.load(Path(folder.name) / 'missing.json'))
        with self.assertRaises(ValueError):
            model.predict([1.0, 0.0, 0.0])

    def test_live_uses_vector_screen_and_never_drops(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        live = LiveComments(Path(folder.name) / 'live.json', clock=lambda: 100.0, upgraded=True)
        self.addCleanup(live.close)
        live._state(live.generation, 'connected', 'Replay', 'room')
        vectors = {'qwe asd zxc': np.array([1, 0, 0, 0], dtype=np.float32),
                   'Miu ơi hôm nay ăn gì': np.array([0, 1, 0, 0], dtype=np.float32)}
        live.director.embedder = SimpleNamespace(model='bge-m3', available=True, prefetch=lambda text: None,
                                                 wait=lambda text, timeout: vectors.get(text))
        with patch('live_actions.ScreenModel.load', return_value=screen_model()):
            live.receive('1', 'An', 'qwe asd zxc', 'm1', platform_id='1')
            live.receive('2', 'Bình', 'Miu ơi hôm nay ăn gì', 'm2', platform_id='2')
        live._embed_screen_cache.pool.shutdown(wait=True)
        spam_row, good_row = live.pending[0], live.pending[1]
        self.assertEqual(live.screen_state(), 'embed')
        self.assertGreater(spam_row['_spam'], .99)
        self.assertLess(good_row['_spam'], .01)
        self.assertGreater(good_row['_worth'], spam_row['_worth'])
        self.assertEqual(len(live.pending), 2)  # the vector screen ranks; it never drops
        self.assertNotIn('_screening', spam_row)

    def test_without_trained_model_rules_stay(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        live = LiveComments(Path(folder.name) / 'live.json', clock=lambda: 100.0, upgraded=True)
        self.addCleanup(live.close)
        live._state(live.generation, 'connected', 'Replay', 'room')
        live.director.embedder = SimpleNamespace(model='bge-m3', available=True, prefetch=lambda text: None)
        with patch('live_actions.ScreenModel.load', return_value=None):
            live.receive('1', 'An', 'Miu ơi hôm nay ăn gì', 'm1', platform_id='1')
        self.assertNotIn('_screening', live.pending[0])
        self.assertEqual(live.screen_state(), 'rule')

    def test_screen_reports_failure_without_vector(self):
        screen = EmbedScreen(SimpleNamespace(available=True, wait=lambda text, timeout: None), screen_model())
        self.addCleanup(screen.close)
        results = []
        screen.submit(dict(comment='x'), lambda row, spam, worth: results.append((spam, worth))).result()
        self.assertEqual(results, [(None, None)])


if __name__ == '__main__':
    unittest.main()
