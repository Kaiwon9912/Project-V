"""M9.2: the decision-model (d3) switch and the choices made without it (network-free)."""
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest

from avatar_actions import ActionSettings
from live_actions import ActionChooser, Brain, CommentScreen, intent_rows, intents_of, rule_worth
from test_live_actions import DirectorPathTests, action_store
import json
import main
from live_director import output_schema, validate_plan
from tiktok_live import LiveComments

# The operator's real list (Hành động AI → VRMA), all tagged neutral.
NAMES = ['Tạo dáng', 'Wave', 'Cúi người', 'Háo hức', 'Gaow', 'Tuyệt vọng', 'Tạo dáng ngầu', 'Kéo búa bao - Búa',
         'Kéo búa bao - Kéo', 'Kéo búa bao - Bao', 'Nhìn chỗ khác', 'Monkey Dance', 'Happy dance', 'Bắn Bang',
         'Vươn người', 'Bất ngờ', 'Vẩy 2 tay', 'Vẩy tay', 'Vẩy 2 tay trên cao']


class KeywordTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.settings = action_store(Path(folder.name) / 'actions', [(name, 'neutral', True) for name in NAMES])
        self.rows = self.settings.snapshot()

    def names(self, text, emotion='neutral', kind='comment'):
        return {row['name'] for row in intent_rows(self.rows, text, emotion, kind)}

    def test_line_words_pick_matching_motions(self):
        self.assertEqual(self.names('Chào Lan nha, vào live đúng lúc ghê!'),
                         {'Wave', 'Vẩy 2 tay', 'Vẩy tay', 'Vẩy 2 tay trên cao'})
        self.assertEqual(self.names('Ủa thật hả, bạn qua màn đó rồi luôn?'), {'Bất ngờ'})
        self.assertEqual(self.names('Tiếc ghê, hôm nay mình không kịp chơi tiếp.'), {'Cúi người', 'Tuyệt vọng'})
        self.assertEqual(self.names('Ai muốn chơi oẳn tù tì với mình không?'),
                         {'Kéo búa bao - Búa', 'Kéo búa bao - Kéo', 'Kéo búa bao - Bao'})
        self.assertEqual(self.names('Haha bạn khen làm mình vui quá!'), {'Háo hức', 'Monkey Dance', 'Happy dance'})
        self.assertEqual(self.names('Hmm, để mình nghĩ chút.'), {'Nhìn chỗ khác'})
        self.assertEqual(self.names('Mình ngầu không nè?'), {'Tạo dáng', 'Tạo dáng ngầu'})

    def test_bạn_is_not_bắn_and_kind_or_emotion_fill_in(self):
        self.assertEqual(self.names('Bạn ơi mình nghe nè.'), set())  # "bạn" folds to "ban": lines are matched accented
        self.assertEqual(self.names('Bắn một phát nè!'), {'Bắn Bang'})
        self.assertEqual(intents_of('Mừng Minh vào phòng nha!', kind='join'), ['greet'])
        self.assertEqual(intents_of('Thật luôn đó.', 'surprised'), ['surprise'])
        self.assertEqual(intents_of('Đúng rồi.', 'neutral'), [])

    def test_chooser_uses_keywords_then_rotates_then_rules(self):
        chooser = ActionChooser(self.settings, seed=3)
        self.addCleanup(chooser.close)
        first = chooser.start('Chào An nha!', 'happy', 'comment')
        self.assertIn(first()['name'], {'Wave', 'Vẩy 2 tay', 'Vẩy tay', 'Vẩy 2 tay trên cao'})
        self.assertEqual(first.source, 'keyword')
        waves = [chooser.start('Chào bạn mới!', 'happy')()['name'] for _ in range(3)]
        self.assertEqual(len(set(waves + [first.cue['name']])), 4)  # all four waving motions in turn
        plain = chooser.start('Đúng rồi đó.', 'neutral')
        plain()
        self.assertEqual(plain.source, 'rule')


class WorthTests(unittest.TestCase):
    def test_rule_worth_orders_comments(self):
        self.assertGreater(rule_worth('chi oi hom nay choi game gi'), rule_worth('Hôm nay trời mưa to ghê'))
        self.assertGreater(rule_worth('Hôm nay trời mưa to ghê'), rule_worth('ok'))
        self.assertGreater(rule_worth('hi'), rule_worth('ok'))
        self.assertLess(rule_worth('❤️❤️❤️ hi'), rule_worth('hi'))
        # "?" and the character's name are scored by LiveDirector.pick, not twice here.
        self.assertEqual(rule_worth('game gì vậy?'), rule_worth('game hay lắm đó'))


class FakeDecider:
    def __init__(self, model, warm_ok=True, log=None):
        self.model, self.warm_ok, self.log = model, warm_ok, log if log is not None else []
        self.calls, self.last_ms = 0, None

    def warm(self):
        self.log.append(('warm', self.model))
        return self.warm_ok

    def unload(self):
        self.log.append(('unload', self.model))

    def healthy(self):
        return True


class FakeClient:
    def __init__(self, installed=('d3:latest',), loaded=()):
        self.installed, self.loaded = list(installed), list(loaded)

    def list(self):
        return dict(models=[dict(model=name) for name in self.installed])

    def ps(self):
        return dict(models=[dict(model=name) for name in self.loaded])


class BrainTests(unittest.TestCase):
    def setUp(self):
        self.log, self.attached, self.notes = [], [], []
        self.chooser = ActionChooser(lambda: None)
        self.client = FakeClient()

    def brain(self, warm_ok=True):
        return Brain(self.chooser, self.client, factory=lambda model: FakeDecider(model, warm_ok, self.log),
                     attach=self.attached.append, notify=self.notes.append)

    def test_on_loads_and_attaches_off_detaches_and_unloads(self):
        brain = self.brain()
        brain.sync(True, 'd3', wait=True)
        self.assertEqual(brain.snapshot()['state'], 'ready')
        self.assertIsNotNone(self.chooser.decider)
        self.assertIsInstance(self.attached[-1], CommentScreen)
        self.assertEqual(self.log, [('warm', 'd3')])
        self.assertIsNone(brain.sync(True, 'd3'))  # no change, no work
        self.client.loaded = ['d3:latest']
        brain.sync(False, 'd3', wait=True)
        self.assertEqual(brain.snapshot(), dict(enabled=False, model='d3', state='off', calls=0, last_ms=None))
        self.assertIsNone(self.chooser.decider)
        self.assertIsNone(self.attached[-1])
        self.assertIn(('unload', 'd3'), self.log)

    def test_off_never_loads_a_model_just_to_unload_it(self):
        brain = self.brain()
        brain.sync(False, 'd3', wait=True)
        self.assertEqual(self.log, [])  # d3 was not in `ollama ps`
        self.client.loaded = ['d3:latest']  # left loaded by an earlier run
        brain.sync(True, 'd3', wait=True)
        brain.sync(False, 'd3', wait=True)
        self.assertEqual(self.log.count(('unload', 'd3')), 1)

    def test_missing_model_and_failed_load_fall_back_to_rules(self):
        self.client.installed = []
        brain = self.brain()
        brain.sync(True, 'd3', wait=True)
        self.assertEqual(brain.snapshot()['state'], 'missing')
        self.assertIsNone(self.chooser.decider)
        self.assertTrue(self.notes and 'd3' in self.notes[-1])
        self.client.installed = ['d3:latest']
        broken = self.brain(warm_ok=False)
        broken.sync(True, 'd3', wait=True)
        self.assertEqual(broken.snapshot()['state'], 'error')
        self.assertIsNone(self.chooser.decider)
        broken.factory = lambda model: FakeDecider(model, True, self.log)
        broken.sync(True, 'd3', wait=True)  # an error is retried on the next save
        self.assertEqual(broken.snapshot()['state'], 'ready')

    def test_changing_the_model_unloads_the_old_one(self):
        self.client.installed = ['d3:latest', 'd4:latest']
        brain = self.brain()
        brain.sync(True, 'd3', wait=True)
        self.client.loaded = ['d3:latest']
        brain.sync(True, 'd4', wait=True)
        self.assertEqual(brain.snapshot()['model'], 'd4')
        self.assertIn(('unload', 'd3'), self.log)
        self.assertEqual(self.chooser.decider.model, 'd4')


class LiveSettingTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.now = 100.0
        self.live = LiveComments(Path(folder.name) / 'live.json', clock=lambda: self.now, upgraded=True)
        self.addCleanup(self.live.close)
        self.live._state(self.live.generation, 'connected', 'Replay', 'room')

    def test_setting_defaults_validation_and_live_apply(self):
        self.assertFalse(self.live.settings['decider'])  # M10: off by default (vector screen + LLM motions)
        self.assertEqual(self.live.settings['decider_model'], 'd3')
        for bad in (dict(decider='no'), dict(decider_model='d3; rm -rf'), dict(decider_model=3)):
            with self.assertRaises(ValueError):
                self.live.configure(bad)
        calls = []
        self.live.brain = SimpleNamespace(sync=lambda enabled, model: calls.append((enabled, model)),
                                          snapshot=lambda: dict(state='off'))
        self.live.configure(dict(decider=False))  # while connected: applies without reconnecting
        self.assertEqual(calls, [(False, 'd3')])
        self.assertFalse(self.live.settings['decider'])
        self.assertEqual(self.live.snapshot()['brain'], dict(state='off', screen='rule'))

    def test_without_screen_comments_get_a_rule_worth(self):
        self.live.receive('1', 'An', 'chi oi hom nay choi game gi', 'm1', platform_id='1')
        row = self.live.pending[-1]
        self.assertEqual(row['_worth'], rule_worth('chi oi hom nay choi game gi'))
        self.assertNotIn('_screening', row)

    def test_turning_screening_off_releases_waiting_comments(self):
        class Screen:
            def submit(self, row, done):
                return object()
        self.live.attach_screen(Screen())
        self.live.receive('1', 'An', 'hello mọi người', 'm1', platform_id='1')
        self.assertTrue(self.live.pending[-1].get('_screening'))
        self.live.attach_screen(None)
        self.assertNotIn('_screening', self.live.pending[-1])
        self.assertIsNone(self.live.screen)


class ModelMotionTests(unittest.TestCase):
    """M9.3: with d3 off the chat model picks the motion in its JSON reply."""
    IDS = ['e1']

    def raw(self, **extra):
        return json.dumps(dict(action='SPEAK', spoken_text='Chào An nha!', emotion='happy',
                               addressed_event_ids=self.IDS, **extra))

    def test_schema_and_plan(self):
        self.assertNotIn('motion', output_schema(self.IDS)['properties'])
        schema = output_schema(self.IDS, ['Wave', 'Bất ngờ'])
        self.assertEqual(schema['properties']['motion']['enum'], ['Neutral', 'Wave', 'Bất ngờ'])
        self.assertNotIn('motion', schema['required'])  # optional: a reply without it still works
        plan = validate_plan(self.raw(motion='Wave'), self.IDS, with_move=True, motions=['Wave'])
        self.assertEqual(tuple(plan), ('Chào An nha!', 'happy', 'answer'))  # unpacks like before
        self.assertEqual(plan.motion, 'Wave')
        self.assertIsNone(validate_plan(self.raw(), self.IDS, with_move=True, motions=['Wave']).motion)
        # a made-up name never fails the line; Neutral means "no motion"
        self.assertIsNone(validate_plan(self.raw(motion='Moonwalk'), self.IDS, with_move=True, motions=['Wave']).motion)
        self.assertEqual(validate_plan(self.raw(motion='Neutral'), self.IDS, with_move=True, motions=['Wave']).motion, 'Neutral')

    def test_chooser_follows_the_model(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        settings = action_store(Path(folder.name) / 'a', [('Wave', 'neutral', True), ('Bất ngờ', 'neutral', True),
                                                          ('Tắt', 'neutral', False)])
        chooser = ActionChooser(settings, seed=1)
        self.addCleanup(chooser.close)
        pending = chooser.start('Đúng rồi.', 'neutral', motion='Bất ngờ')  # a line no keyword matches
        self.assertEqual(pending()['name'], 'Bất ngờ')
        self.assertEqual(pending.source, 'llm')
        again = chooser.start('Đúng rồi.', 'neutral', motion='bất ngờ')  # just played: not twice in a row
        self.assertNotEqual(again()['name'], 'Bất ngờ')
        none = chooser.start('Chào!', 'happy', motion='Neutral')  # the model chose no motion
        self.assertEqual(none()['name'], 'Phản hồi LIVE')
        fresh = ActionChooser(settings, seed=1)
        self.addCleanup(fresh.close)
        self.assertEqual(fresh.start('Chào!', 'happy', motion='Tắt')()['name'], 'Wave')  # disabled: never played


class ModelMotionDirectorTests(DirectorPathTests):
    def chat_with(self, motions):
        texts = iter(['Chào An nha, vui ghê!', 'Game kinh dị thì mình mê lắm luôn.', 'Mưa to nhớ mang áo mưa nha.'])
        seen = []

        def chat(**kwargs):
            context = json.loads(kwargs['messages'][-1]['content'])
            fmt = kwargs['format']['properties']
            seen.append(('motion' in fmt, kwargs['messages'][0]['content']))
            reply = dict(action='SPEAK', spoken_text=next(texts), emotion='happy',
                         addressed_event_ids=[event['id'] for event in context['events']])
            if 'motion' in fmt:
                reply['motion'] = next(motions)
            return {'message': {'content': json.dumps(reply)}}
        self.client.chat.side_effect = chat
        return seen

    def test_d3_off_chat_model_picks_motions(self):
        seen = self.chat_with(iter(['Vẫy tay', 'Bất ngờ', 'Neutral']))
        main.LIVE_ACTIONS = ActionChooser(lambda: main.ACTION_SETTINGS)  # as main._setup_decider does at start
        self.addCleanup(main.LIVE_ACTIONS.close)
        self.run_comments(3)
        self.assertEqual(self.cue_names, ['Vẫy tay', 'Bất ngờ', 'Phản hồi LIVE'])
        self.assertTrue(all(offered for offered, _ in seen))
        self.assertTrue(all('Trường motion' in prompt for _, prompt in seen))
        rows = [json.loads(line) for line in (self.root / 'responses.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual([row['action_source'] for row in rows], ['llm', 'llm', 'generic'])

    def test_d3_on_the_chat_model_is_not_asked(self):
        seen = self.chat_with(iter([]))
        main.LIVE_ACTIONS = ActionChooser(lambda: main.ACTION_SETTINGS, SimpleNamespace(healthy=lambda: True))
        self.addCleanup(main.LIVE_ACTIONS.close)
        self.run_comments(1)
        self.assertEqual([offered for offered, _ in seen], [False])
        self.assertTrue(all('Trường motion' not in prompt for _, prompt in seen))


if __name__ == '__main__':
    unittest.main()
