"""M14: in a quiet room, join greetings are spaced out and stories/proactive lines fill the time."""
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import main
from tiktok_live import LiveComments


class Clock:
    def __init__(self):
        self.now = 1000.

    def __call__(self):
        return self.now


class QuietRoomJoinTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clock = Clock()
        self.live = LiveComments(self.root / 'live.json', clock=self.clock, upgraded=True)
        self.addCleanup(self.live.close)
        self.live.configure({'proactive_live': True})
        self.live._state(self.live.generation, 'connected', 'Replay', 'room')
        self.turns = []  # (time, kind, text)
        client = Mock()

        def chat(**kwargs):
            context = json.loads(kwargs['messages'][-1]['content'])
            kind = context.get('proactive', {}).get('kind', 'comment')
            return {'message': {'content': json.dumps({
                'action': 'SPEAK', 'spoken_text': f'Câu {kind} số {len(self.turns)}.', 'emotion': 'happy',
                'addressed_event_ids': [e['id'] for e in context['events']]})}}

        def speak(voice, text, cancel, cue=None, **_):
            self.turns.append((self.clock.now, (getattr(cancel, 'track', None) or {}).get('kind'), text))
            self.clock.now += max(1.5, len(text) / 14)
            return True

        client.chat.side_effect = chat
        self.client = client
        for target, kwargs in [
            ('main.CHAT_SETTINGS', {'new': SimpleNamespace(snapshot=lambda: {'role': '', 'style': ''})}),
            ('main.MODEL_RESOLVER', {'new': SimpleNamespace(resolve=lambda *_: 'test-model')}),
            ('main.notify', {}),
            ('main.response_log.LOG_PATH', {'new': self.root / 'responses.jsonl'}),
            ('main.speak', {'side_effect': speak}),
        ]:
            patcher = patch(target, **kwargs)
            self.addCleanup(patcher.stop)
            patcher.start()

    def run_room(self, seconds, joins):
        """``joins``: list of (offset seconds, name). Runs the single worker like the app does."""
        cancel, gate = threading.Event(), threading.Lock()
        start = self.clock.now
        pending = sorted(joins)
        count = 0
        while self.clock.now < start + seconds:
            while pending and start + pending[0][0] <= self.clock.now:
                _, name = pending.pop(0)
                count += 1
                self.live.receive_join(name, f'join{count}', self.live.generation)
            if not main.answer_live_comment(self.client, None, Mock(), self.live, cancel, gate):
                self.clock.now += .25

    def greetings(self):
        return [(at, text) for at, kind, text in self.turns if kind == 'join']

    def test_steady_trickle_of_joins_gets_few_greetings_and_many_stories(self):
        # One new viewer every 15 s for 10 minutes, and three of them come back later.
        joins = [(15 * i, f'Khách {i}') for i in range(40)] + [(300, 'Khách 1'), (420, 'Khách 2'), (500, 'Khách 3')]
        self.run_room(600, joins)
        greetings = self.greetings()
        proactive = [t for t in self.turns if t[1] == 'idle']
        self.assertGreaterEqual(len(greetings), 2)
        self.assertLessEqual(len(greetings), 6)  # 600 s / 120 s gap; before M14 almost one per join
        gaps = [b[0] - a[0] for a, b in zip(greetings, greetings[1:])]
        self.assertGreaterEqual(min(gaps), 120 - 1e-6)
        self.assertGreater(len(proactive), 8 * len(greetings))
        self.assertTrue(any('story' in text for _, kind, text in self.turns if kind == 'idle'))
        # Nobody is greeted twice, even after leaving and coming back.
        named = [text for _, text in greetings]
        for name in ('Khách 1,', 'Khách 2,', 'Khách 3,'):
            self.assertLessEqual(sum(text.replace(' và ', ', ').count(name) for text in named), 1)

    def test_gap_setting_and_rejoin(self):
        self.live.configure({'join_gap': 300})
        self.run_room(400, [(5, 'An'), (60, 'Bình'), (200, 'An')])
        greetings = self.greetings()
        self.assertEqual(len(greetings), 1)
        self.assertIn('An', greetings[0][1])
        with self.assertRaisesRegex(ValueError, 'join_gap'):
            self.live.configure({'join_gap': 5})

    def test_stream_status_line_counts_as_the_greeting(self):
        live = self.live
        live.receive_join('Chi', 'j1', live.generation)
        row = dict(id='x', kind='idle', _brief=dict(kind='stream_status'), viewer='', comment='',
                   _generation=live.generation)
        live.active = row
        live.finish(row, 'replied', 'Chào các bạn mới vào nha!')
        self.assertFalse(live.joiners)
        self.assertIsNone(live.receive_join('Chi', 'j2', live.generation) and None)
        self.assertFalse(live.joiners)  # Chi was covered by the group hello

    def test_greeting_leads_back_into_the_story(self):
        planner = self.live.director.planner
        stories = planner.content.get('stories')
        planner.story = dict(title=stories[0]['title'], episodes=list(stories[0]['episodes']), episode=1)
        row = dict(viewer='Dung', _actor=None)
        text = self.live.join_text(row)
        self.assertIn(stories[0]['title'], text)
        self.assertIn('Dung', text)
        planner.story['episode'] = len(stories[0]['episodes'])  # finished story
        self.assertNotIn(stories[0]['title'], self.live.join_text(row))


if __name__ == '__main__':
    unittest.main()
