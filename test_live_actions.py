"""M9: varied LIVE motions from the action list and comment screening (network-free)."""
from concurrent.futures import Future
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, PropertyMock, patch

from avatar_actions import ActionSettings
import live_actions
from live_actions import ActionChooser, CommentScreen, Decider, GENERIC_CUE, noise_reason
import main
from tiktok_live import LiveComments


def action_store(root, rows):
    """An ActionSettings folder with one dummy VRMA per row (``file`` only checks it exists)."""
    root = Path(root)
    root.mkdir(parents=True, exist_ok=True)
    stored = []
    for index, (name, emotion, enabled) in enumerate(rows):
        file = f'a{index}.vrma'
        (root / file).write_bytes(b'glTF')
        stored.append(dict(id=f'id{index}', file=file, name=name, emotion=emotion, enabled=enabled))
    (root / 'actions.json').write_text(json.dumps(stored, ensure_ascii=False), encoding='utf-8')
    return ActionSettings(root)


class FakeDecider:
    """Answers like /v1/systemone: ``prefer`` maps a word of the line to an action name."""

    def __init__(self, prefer=None, none=0.0, delay=0.0, fail=False, second=None):
        self.prefer, self.none, self.delay, self.fail = prefer or {}, none, delay, fail
        self.second = second  # an action name with a middling score on every line
        self.calls = []

    def healthy(self):
        return True

    def choose(self, state, instructions, criteria):
        self.calls.append((state, dict(criteria)))
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise OSError('down')
        wanted = next((name for word, name in self.prefer.items() if word in state), None)
        scores = {label: (.9 if text == wanted else .3 if text == self.second else .01)
                  for label, text in criteria.items()}
        scores[live_actions.NONE_LABEL] = self.none
        return scores


class ChooserTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)

    def chooser(self, rows, decider=None, **kwargs):
        chooser = ActionChooser(action_store(self.root / 'actions', rows), decider, seed=1, **kwargs)
        self.addCleanup(chooser.close)
        return chooser

    def test_rule_matches_emotion_and_never_repeats_back_to_back(self):
        chooser = self.chooser([('Vui', 'happy', True), ('Nhảy', 'happy', True), ('Buồn', 'sad', True)])
        picks = [chooser.start('Hay quá!', 'happy')()['name'] for _ in range(6)]
        self.assertTrue(set(picks) <= {'Vui', 'Nhảy'})
        self.assertTrue(all(a != b for a, b in zip(picks, picks[1:])), picks)
        self.assertEqual(chooser.start('Tiếc ghê.', 'sad')()['name'], 'Buồn')
        cue = chooser.start('Tiếc ghê.', 'sad')()
        self.assertNotEqual(cue['name'], 'Buồn')  # the only sad motion was just used
        self.assertEqual(cue['emotion'], 'sad')   # the line's emotion stays on the cue

    def test_rotation_spreads_over_recent_lines(self):
        chooser = self.chooser([(f'Động tác {i}', 'neutral', True) for i in range(5)])
        picks = [chooser.start('Ừ đúng rồi.', 'neutral')()['id'] for _ in range(8)]
        for index in range(len(picks) - 3):
            self.assertEqual(len(set(picks[index:index + 4])), 4, picks)  # window 3: four in a row differ

    def test_empty_list_and_disabled_or_deleted_rows_fall_back(self):
        empty = self.chooser([])
        self.assertEqual(empty.start('Chào!', 'happy')(), dict(id=None, name=GENERIC_CUE, emotion='happy'))
        chooser = self.chooser([('Tắt', 'happy', False), ('Mất file', 'happy', True), ('Bật', 'happy', True)])
        (self.root / 'actions' / 'a1.vrma').unlink()
        picks = {chooser.start('Hay!', 'happy')()['name'] for _ in range(5)}
        self.assertEqual(picks, {'Bật'})
        only_disabled = ActionChooser(action_store(self.root / 'off', [('Tắt', 'happy', False)]))
        self.assertEqual(only_disabled.start('Hay!', 'happy')()['name'], GENERIC_CUE)
        with patch('main.ACTION_SETTINGS', None), patch('main.UI', None):
            self.assertEqual(main._live_cue('Hi', 'happy'), dict(id=None, name=GENERIC_CUE, emotion='happy'))

    def test_model_choice_is_used_but_not_twice_in_a_row(self):
        decider = FakeDecider({'Chào': 'Vẫy tay', 'Ủa': 'Bất ngờ'}, second='Gật đầu')
        chooser = self.chooser([('Vẫy tay', 'neutral', True), ('Bất ngờ', 'neutral', True),
                                ('Gật đầu', 'neutral', True), ('Tạo dáng', 'neutral', True)], decider, grace=2)
        first = chooser.start('Chào Lan nha!', 'happy', 'join')
        self.assertEqual(first()['name'], 'Vẫy tay')
        self.assertEqual(first.source, 'model')
        self.assertIn('chào người mới vào', decider.calls[0][0])
        again = chooser.start('Chào Minh nữa nè!', 'happy', 'join')()
        self.assertEqual(again['name'], 'Gật đầu')  # the model's best is left out: just played
        self.assertNotIn('Vẫy tay', decider.calls[1][1].values())
        self.assertEqual(chooser.start('Ủa thật hả?', 'surprised')()['name'], 'Bất ngờ')

    def test_standing_still_only_when_clear_and_never_twice(self):
        decider = FakeDecider(none=.95)
        chooser = self.chooser([('Vẫy tay', 'neutral', True), ('Gật đầu', 'neutral', True)], decider, grace=2)
        self.assertEqual(chooser.start('Ừ.', 'neutral')()['name'], GENERIC_CUE)
        self.assertNotEqual(chooser.start('Ừ.', 'neutral')()['name'], GENERIC_CUE)
        decider.none = .3
        self.assertNotEqual(chooser.start('Ừ.', 'neutral')()['name'], GENERIC_CUE)

    def test_late_or_failing_model_never_delays_the_cue(self):
        rows = [('Vẫy tay', 'neutral', True), ('Gật đầu', 'neutral', True)]
        slow = self.chooser(rows, FakeDecider({'Chào': 'Vẫy tay'}, delay=.5), grace=.01)
        started = time.perf_counter()
        pending = slow.start('Chào!', 'happy')
        cue = pending()
        self.assertLess(time.perf_counter() - started, .3)
        self.assertEqual(pending.source, 'keyword')  # M9.2: "Chào" -> a waving motion, no model
        self.assertEqual(cue['name'], 'Vẫy tay')
        broken = ActionChooser(action_store(self.root / 'b', rows), FakeDecider(fail=True), grace=1)
        self.addCleanup(broken.close)
        pending = broken.start('Chào!', 'happy')
        self.assertEqual(pending()['name'], 'Vẫy tay')
        self.assertEqual(pending.source, 'keyword')

    def test_decider_request_and_rest_after_failures(self):
        bodies = []

        def post(body):
            bodies.append(body)
            if body['state'] == 'boom':
                raise OSError('refused')
            return dict(answers=dict(q=dict(type='choice', choice='m0', probabilities=dict(m0=.8, m1=.2)),
                                     spam=dict(noul=.9), worth=dict(noul=.1)))
        decider = Decider('d3', post=post)
        self.assertEqual(decider.choose('x', 'q?', dict(m0='A', m1='B')), dict(m0=.8, m1=.2))
        self.assertEqual(bodies[0]['questions']['q']['criteria'], dict(m0='A', m1='B'))
        self.assertEqual(bodies[0]['model'], 'd3')
        self.assertEqual(decider.screen('😂'), (.9, .1))
        for _ in range(3):
            with self.assertRaises(OSError):
                decider.ask('boom', {})
        self.assertFalse(decider.healthy())
        self.assertTrue(Decider.installed(SimpleNamespace(list=lambda: dict(models=[dict(model='d3:latest')])), 'd3'))
        self.assertFalse(Decider.installed(SimpleNamespace(list=lambda: dict(models=[])), 'd3'))


class NoiseTests(unittest.TestCase):
    def test_rule_noise(self):
        for text, reason in [('😂😂😂', 'emoji_only'), ('❤️❤️', 'emoji_only'), ('...', 'emoji_only'),
                             ('11111', 'number_only'), ('aaaaaa', 'repeated'), ('HHHH', 'repeated'),
                             ('follow mình đi', 'promo'), ('tương tác chéo nha', 'promo'), ('ib em nhé', 'promo')]:
            self.assertEqual(noise_reason(text), reason, text)
        for text in ('hi', 'chị xinh quá 😍', 'ok', 'game gì vậy?', 'hahaha', '2048 khó ghê',
                     'chị có follow ai không?', 'mình mới follow chị nè'):
            self.assertEqual(noise_reason(text), '', text)


class ScreenTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.now = 100.0
        self.live = LiveComments(Path(folder.name) / 'live.json', clock=lambda: self.now, upgraded=True)
        self.addCleanup(self.live.close)
        self.live._state(self.live.generation, 'connected', 'Replay', 'room')

    def receive(self, user, text, message_id):
        return self.live.receive(user, 'Người ' + user, text, message_id, platform_id=user)

    def states(self):
        return {row['comment']: row['state'] for row in self.live.snapshot()['comments']}

    def test_emoji_and_number_comments_are_never_queued(self):
        self.assertIsNone(self.receive('1', '😂😂😂', 'm1'))
        self.assertIsNone(self.receive('2', '11111', 'm2'))
        self.assertIsNotNone(self.receive('3', 'chị ơi chơi game gì?', 'm3'))
        self.assertEqual([row['comment'] for row in self.live.pending], ['chị ơi chơi game gì?'])
        self.assertIn('noise_emoji_only', [item['reason'] for item in self.live.director.audit])

    def test_model_screen_drops_spam_and_ranks_by_worth(self):
        verdicts = {'shop quần áo giá rẻ ghé xem nha': (.9, .1), 'trời mưa à?': (.05, .2), 'chị hát bài gì?': (.02, .95)}
        calls = []

        class Screen:
            def submit(self, row, done):
                calls.append(row['comment'])
                self.pending = getattr(self, 'pending', []) + [(row, done)]
                return Future()
        screen = self.live.screen = Screen()
        for index, text in enumerate(verdicts):
            self.receive(str(index), text, f'm{index}')
        self.assertEqual(calls, list(verdicts))
        self.now += 1
        # After a first turn the 2 s gathering wait is off; only the screening wait holds them.
        with patch.object(type(self.live.director), 'turns', new_callable=PropertyMock, return_value=[{}]):
            self.assertIsNone(self.live.take(), 'comments still screening wait (≤ 1.5 s)')
        for row, done in screen.pending:
            done(row, *verdicts[row['comment']])
        self.now += 1.5
        self.assertEqual(self.states()['shop quần áo giá rẻ ghé xem nha'], 'skipped')
        self.assertIn('spam_model', [item['reason'] for item in self.live.director.audit])
        picked = self.live.take()
        self.assertEqual(picked['comment'], 'chị hát bài gì?')

    def test_screen_failure_or_slowness_keeps_the_comment(self):
        class Screen:
            def submit(self, row, done):
                self.row, self.done = row, done
                return Future()
        screen = self.live.screen = Screen()
        self.receive('1', 'hello mọi người', 'm1')
        self.now += 1.6  # past SCREEN_WAIT: the comment is answered without a verdict
        self.now += 1
        self.assertEqual(self.live.take()['comment'], 'hello mọi người')
        screen.done(screen.row, None, None)  # a late failure changes nothing
        self.assertNotIn('_screening', screen.row)

    def test_comment_screen_threshold(self):
        self.assertTrue(CommentScreen.is_spam(.9, .2))
        self.assertFalse(CommentScreen.is_spam(.9, .7))  # spam-looking but worth an answer ("hi ❤️")
        self.assertFalse(CommentScreen.is_spam(.5, .1))
        self.assertFalse(CommentScreen.is_spam(None, None))


class DirectorPathTests(unittest.TestCase):
    """Several LIVE lines through answer_live_comment get different motions."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        self.now = 100.0
        self.live = LiveComments(root / 'live.json', clock=lambda: self.now, upgraded=True)
        self.addCleanup(self.live.close)
        self.live._state(self.live.generation, 'connected', 'Replay', 'test-room')
        self.cue_ids, self.cue_names, self.emotions = [], [], []
        texts = iter(['Chào An nha, vui ghê!', 'Game kinh dị thì mình mê lắm luôn.',
                      'Ủa bạn qua màn đó rồi hả, giỏi thật!', 'Bánh mì sáng nay ngon tuyệt cú mèo.',
                      'Mưa to vậy nhớ mang áo mưa đó nha.', 'Mèo nhà bạn tên gì dễ thương thế.'])

        def chat(**kwargs):
            context = json.loads(kwargs['messages'][-1]['content'])
            return {'message': {'content': json.dumps({
                'action': 'SPEAK', 'spoken_text': next(texts), 'emotion': 'happy',
                'addressed_event_ids': [event['id'] for event in context['events']]})}}

        def play(voice, text, cancel, cue=None, **_):
            if cue is not None:
                cue = cue() if callable(cue) else cue
                self.cue_ids.append(cue['id'])
                self.cue_names.append(cue['name'])
                self.emotions.append(cue['emotion'])
            return True

        self.client = Mock()
        self.client.chat.side_effect = chat
        settings = action_store(root / 'actions', [('Vẫy tay', 'happy', True), ('Gật đầu', 'neutral', True),
                                                   ('Bất ngờ', 'surprised', True), ('Happy dance', 'happy', True),
                                                   ('Tắt rồi', 'happy', False)])
        for target, kwargs in [
            ('main.CHAT_SETTINGS', {'new': SimpleNamespace(snapshot=lambda: {'role': '', 'style': ''})}),
            ('main.MODEL_RESOLVER', {'new': SimpleNamespace(resolve=lambda *_: 'test-model')}),
            ('main.notify', {}),
            ('main.response_log.LOG_PATH', {'new': root / 'responses.jsonl'}),
            ('main.speak', {'side_effect': play}),
            ('main.ACTION_SETTINGS', {'new': settings}),
            ('main.LIVE_ACTIONS', {'new': None}),
        ]:
            patcher = patch(target, **kwargs)
            self.addCleanup(patcher.stop)
            patcher.start()
        self.root = root

    def run_comments(self, count):
        for index in range(count):
            self.live.receive(str(index), f'Người {index}', f'Câu hỏi số {index} về chuyện {index}?',
                              f'c{index}', platform_id=str(index))
            self.now += 3
            self.assertTrue(main.answer_live_comment(self.client, Mock(), Mock(), self.live,
                                                     threading.Event(), threading.Lock()))
            self.now += 12

    def test_live_lines_get_varied_actions_from_the_list(self):
        self.run_comments(6)
        self.assertEqual(len(self.cue_ids), 6)
        self.assertNotIn(None, self.cue_ids)
        self.assertNotIn('id4', self.cue_ids)  # disabled
        self.assertGreaterEqual(len(set(self.cue_ids)), 3, self.cue_names)
        self.assertTrue(all(a != b for a, b in zip(self.cue_ids, self.cue_ids[1:])), self.cue_names)
        self.assertEqual(set(self.emotions), {'happy'})
        rows = [json.loads(line) for line in (self.root / 'responses.jsonl').read_text(encoding='utf-8').splitlines()]
        self.assertEqual([row['action_id'] for row in rows], self.cue_ids)
        sources = {row['action_source'] for row in rows}
        self.assertTrue(sources <= {'rule', 'keyword'} and 'keyword' in sources, sources)

    def test_decision_model_drives_the_choice_on_the_director_path(self):
        decider = FakeDecider({'Chào': 'Vẫy tay', 'Ủa': 'Bất ngờ', 'mê': 'Happy dance'})
        main.LIVE_ACTIONS = ActionChooser(lambda: main.ACTION_SETTINGS, decider, grace=2)
        self.addCleanup(main.LIVE_ACTIONS.close)
        self.run_comments(3)
        self.assertEqual(self.cue_names, ['Vẫy tay', 'Happy dance', 'Bất ngờ'])
        self.assertEqual(len(decider.calls), 3)

    def test_empty_action_list_keeps_the_generic_cue(self):
        main.ACTION_SETTINGS = action_store(self.root / 'none', [])
        self.run_comments(2)
        self.assertEqual(self.cue_names, [GENERIC_CUE, GENERIC_CUE])
        self.assertEqual(self.cue_ids, [None, None])


if __name__ == '__main__':
    unittest.main()
