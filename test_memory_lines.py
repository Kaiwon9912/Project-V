"""M8.6: lines drawn from memory (lore, past_live, open_loop, running_joke), telemetry, the
dashboard's guard rates and the scenario "06 · Buổi thứ hai"."""
import json
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import main
from comment_simulator import examples, validate
from live_director import LiveDirector
from live_proactive import KINDS, MEMORY_KINDS
from long_memory import LongTermMemory
from tiktok_live import LiveComments

ITEMS = [('self', 'fact', 'Miu sợ ma thật nhưng vẫn mê chơi game kinh dị.'),
         ('self', 'preference', 'Miu thích màu tím, phòng live toàn đèn tím.'),
         ('room', 'joke', 'Cả phòng gọi Miu là "mèo hét" vì Miu hay hét khi chơi game.'),
         ('room', 'promise', 'Miu hứa sẽ hát một bài cho cả phòng.'),
         ('episode', 'summary', '17/11, 33 phút: Miu thử game Phòng Số 9, qua được màn 2.')]


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


class Wall:
    def __init__(self, clock, start=1_700_000_000.0):
        self.clock, self.start = clock, start

    def __call__(self):
        return self.start + self.clock.now  # wall time moves with the test clock


def seeded_store(clock, items=ITEMS):
    store = LongTermMemory(':memory:', wall=Wall(clock))
    for scope, kind, text in items:
        store.add(scope, kind, text, source_session='live-1')
    return store


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.director = LiveDirector(self.clock)
        self.director.planner.opened = True

    def kinds(self, minutes=60, step=8):
        """Proactive lines over ``minutes`` of a quiet room, each one "heard"."""
        told = []
        for _ in range(int(minutes * 60 / step)):
            self.clock.now += step
            brief = self.director.take_proactive()
            self.director.delivered(dict(id=brief['id'], kind='idle', _brief=brief), 'replied',
                                    f'Lời chủ động số {len(told)} về {brief["kind"]}.')
            told.append((self.clock.now, brief))
        return told

    def test_no_memory_lines_without_the_store_or_with_an_empty_one(self):
        self.assertEqual(self.director.planner_context(self.clock.now)['memory'], {})
        self.assertFalse([b for _, b in self.kinds(30) if b['kind'] in MEMORY_KINDS])
        self.director.long = LongTermMemory(':memory:').bind()  # attached but empty
        self.assertEqual(self.director.planner_context(self.clock.now)['memory'], {})
        self.assertFalse([b for _, b in self.kinds(30) if b['kind'] in MEMORY_KINDS])

    def test_memory_kinds_are_spaced_and_each_memory_is_told_once(self):
        store = seeded_store(self.clock)
        self.director.long = store.bind()
        self.director.recall_per_turn = 0  # only memory lines use the items here
        told = self.kinds(60)
        memory = [(at, b) for at, b in told if b['kind'] in MEMORY_KINDS]
        self.assertEqual({b['kind'] for _, b in memory}, set(MEMORY_KINDS))
        for kind in MEMORY_KINDS:
            times = [at for at, b in memory if b['kind'] == kind]
            self.assertTrue(all(b - a >= 300 for a, b in zip(times, times[1:])), (kind, times))
        told_ids = [(b['data']['memory']['source'], b['data']['memory']['id'], b['kind']) for _, b in memory]
        for source, item_id, kind in set(told_ids):
            limit = 2 if kind == 'running_joke' else 1
            self.assertLessEqual(told_ids.count((source, item_id, kind)), limit)
        # Heard memories count as used in the store, once per line that told them.
        self.assertEqual({i['id']: i['use_count'] for i in store.items.values()},
                         {i: sum(1 for _, b in memory if b['data']['memory']['id'] == i) for i in store.items})
        self.assertEqual(sum(1 for _, b in memory if b['kind'] == 'past_live'), 1)
        self.assertEqual(sum(1 for _, b in memory if b['kind'] == 'running_joke'), 2)  # the joke twice

    def test_the_brief_carries_the_memory_and_recall_does_not_repeat_it(self):
        self.director.long = seeded_store(self.clock).bind()
        self.clock.now += 300
        ctx = self.director.planner_context(self.clock.now)
        self.assertEqual(set(ctx['memory']), set(MEMORY_KINDS))
        brief = self.director.planner._brief('past_live', ctx, self.clock.now)
        self.assertIn('Phòng Số 9', brief['instruction'])
        self.assertTrue(brief['fallback'].startswith('Miu còn nhớ buổi live trước nè: Miu thử game'))
        self.assertTrue(brief['invite'])
        self.assertNotIn('memory', self.director.context([], brief))

    def test_a_skipped_memory_line_is_not_marked_used(self):
        store = seeded_store(self.clock)
        self.director.long = store.bind()
        self.clock.now += 300
        brief = self.director.planner._brief('lore', self.director.planner_context(self.clock.now), self.clock.now)
        self.director.skip_brief(brief)
        self.assertEqual(sum(i['use_count'] for i in store.items.values()), 0)
        self.assertEqual(self.director.planner.memory_used, {})

    def test_candidates_leave_out_resting_topics_used_items_and_this_session(self):
        store = seeded_store(self.clock, [('self', 'preference', 'Miu mê trà sữa trân châu đường đen.')] + ITEMS[4:])
        self.director.long = store.bind()
        self.director.memory_session = 'live-1'  # the episode is this session's own
        self.assertNotIn('past_live', self.director.planner_context(self.clock.now)['memory'])
        self.director.memory_session = 'live-2'
        self.assertIn('past_live', self.director.planner_context(self.clock.now)['memory'])
        for n in range(3):  # "trà sữa trân châu" in 3 of the last 6 lines: it rests
            self.clock.now += 10
            self.director.delivered(dict(id=f'i{n}', kind='idle', _brief={}), 'replied', f'Trà sữa trân châu số {n} ngon ghê.')
        self.assertTrue(self.director.guard.resting)
        self.assertNotIn('lore', self.director.planner_context(self.clock.now)['memory'])
        self.clock.now += 3600
        lore = self.director.planner_context(self.clock.now)['memory']['lore']
        store.mark_used([lore['id']])  # offered by recall a moment ago
        self.assertNotIn('lore', self.director.planner_context(self.clock.now)['memory'])

    def test_session_notes_give_open_loops_and_jokes_without_long_term_items(self):
        self.director.long = LongTermMemory(':memory:').bind()
        notes = self.director.notes
        notes.items.append(notes._new('loop', 'Miu hứa cuối buổi sẽ đọc tên ba bạn chat nhiều nhất', self.clock.now, False))
        notes.items.append(notes._new('joke', 'Phòng gọi nút 2048 sai là "nước Miu"', self.clock.now, False))
        memory = self.director.planner_context(self.clock.now)['memory']
        self.assertEqual((memory['open_loop']['source'], memory['running_joke']['source']), ('note', 'note'))

    def test_kinds_table(self):
        for kind in MEMORY_KINDS:
            self.assertEqual(KINDS[kind][0], 300)


class TelemetryTests(unittest.TestCase):
    def test_recall_and_guard_fields_reach_the_turn_log_and_the_rates(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            root = Path(folder)
            clock = Clock()
            live = LiveComments(root / 'live.json', clock=clock, upgraded=True)
            try:
                live.configure({'read_comment': False})
                live._state(live.generation, 'connected', 'Replay', 'room')
                live.director.notes.items.append(live.director.notes._new(
                    'said', 'Bảo: "Miu chơi game kinh dị không" → đã đáp: "Miu sợ game kinh dị lắm"', clock.now, False))
                client = Mock()
                answers = iter(['Ôi trời, game kinh dị thì Miu vẫn sợ lắm luôn đó.',
                                'Ôi trời, tối qua Miu còn nằm mơ thấy ma nữa kìa.',
                                'Ôi trời, chắc mai Miu bật đèn sáng trưng mới dám chơi.'])
                client.chat.side_effect = lambda **kw: {'message': {'content': json.dumps({
                    'action': 'SPEAK', 'spoken_text': next(answers),
                    'emotion': 'happy', 'addressed_event_ids': [e['id'] for e in json.loads(kw['messages'][-1]['content'])['events']]})}}
                log = root / 'responses.jsonl'
                with patch('main.CHAT_SETTINGS', SimpleNamespace(snapshot=lambda: {'role': '', 'style': ''})), \
                        patch('main.MODEL_RESOLVER', SimpleNamespace(resolve=lambda *_: 'test-model')), \
                        patch('main.notify'), patch('main.response_log.LOG_PATH', log), \
                        patch('main.speak', side_effect=lambda *a, **k: True):
                    for n, text in enumerate(('Miu có sợ game kinh dị không', 'Miu nằm mơ gì vậy', 'Mai Miu chơi tiếp không')):
                        clock.now += 30
                        live.receive(f'u{n}', f'Bạn{n}', text, f'm{n}')
                        while not main.answer_live_comment(client, None, Mock(), live, threading.Event(), threading.Lock()):
                            clock.now += .5
                rows = [json.loads(line) for line in log.read_text(encoding='utf-8').splitlines()]
                turns = [r for r in rows if r.get('turn_kind') == 'comment']
                self.assertEqual(len(turns), 3)
                self.assertEqual(turns[0]['memory_hits'], 1)  # the session note about "game kinh dị"
                self.assertIsInstance(turns[0]['recall_ms'], float)
                self.assertIsNone(turns[0]['embed_used'])  # no embedder in this test
                self.assertTrue(turns[2]['guard_phrase_cut'])  # "Ôi trời" a third time in 10 lines
                rates = live.snapshot()['director']['guard_rates']
                self.assertEqual((rates['turns'], rates['phrase_cut'], rates['question_cut']), (3, 1, 0))
                clock.now += 1801
                self.assertEqual(live.director.guard_rates()['turns'], 0)  # 30-minute window
            finally:
                live.close()


class ScenarioTests(unittest.TestCase):
    """"06 · Buổi thứ hai" through the real director, with a fake model."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clock = Clock(100.0)
        self.contexts = []
        self.client = Mock()

        def chat(**kwargs):
            context = json.loads(kwargs['messages'][-1]['content'])
            self.contexts.append((self.clock.now, context))
            n = len(self.contexts)
            return {'message': {'content': json.dumps({
                'action': 'SPEAK', 'spoken_text': f'Câu trả lời thứ {n} của Miu, số {n * 7919 % 1000}.', 'emotion': 'happy',
                'addressed_event_ids': [e['id'] for e in context['events']]})}}
        self.client.chat.side_effect = chat
        for target, kwargs in [
            ('main.CHAT_SETTINGS', {'new': SimpleNamespace(snapshot=lambda: {'role': '', 'style': ''})}),
            ('main.MODEL_RESOLVER', {'new': SimpleNamespace(resolve=lambda *_: 'test-model')}),
            ('main.notify', {}), ('main.response_log.LOG_PATH', {'new': self.root / 'responses.jsonl'}),
            ('main.speak', {'side_effect': lambda voice, text, *a, **k: setattr(self.clock, 'now', self.clock.now + 3) or True}),
        ]:
            patcher = patch(target, **kwargs)
            self.addCleanup(patcher.stop)
            patcher.start()

    def play(self, **settings):
        live = LiveComments(self.root / 'live.json', clock=self.clock, upgraded=True)
        self.addCleanup(live.close)
        live.configure(dict({'proactive_live': True, 'read_comment': False}, **settings))
        scenario = next(s for s in examples() if s['name'].startswith('06'))
        told = []
        planner = live.director.planner
        original = planner.used_brief
        planner.used_brief = lambda brief, spoken='': (told.append((self.clock.now, brief['kind'], brief.get('data', {}).get('memory'))),
                                            original(brief, spoken))[1]
        live.simulator.start(scenario, background=False)
        cancel, gate = threading.Event(), threading.Lock()
        end = self.clock.now + 900
        while self.clock.now < end:
            live.simulator.tick()
            if not main.answer_live_comment(self.client, None, Mock(), live, cancel, gate):
                self.clock.now += .5
            live.game_tick()
        return live, told

    def test_the_second_session_remembers_and_retells(self):
        live, told = self.play()
        # The first comment mentioning "hôm qua" gets the last session's summary (then it rests 10 minutes).
        asked = [c for _, c in self.contexts if any('hôm qua' in e.get('text', '').lower() for e in c['events'])]
        self.assertGreaterEqual(len(asked), 2)
        self.assertIn('past_live', [m['about'] for m in asked[0].get('memory', [])])
        self.assertNotIn('past_live', [m['about'] for m in asked[1].get('memory', [])])
        # The room's joke reached a prompt by its words ("mèo hét"); in this run a story line got it first.
        self.assertTrue(any(m['about'] == 'room' for _, c in self.contexts for m in c.get('memory', [])))
        kinds = [kind for _, kind, _ in told if kind in MEMORY_KINDS]
        self.assertGreaterEqual(len(set(kinds)), 3, kinds)
        for kind in MEMORY_KINDS:
            times = [at for at, k, _ in told if k == kind]
            self.assertTrue(all(b - a >= 300 for a, b in zip(times, times[1:])), (kind, times))
        self.assertTrue(any(i['use_count'] for i in live.sim_store.items.values()))
        # Nothing of the scenario reached the real store: a simulation never opens it.
        self.assertIsNone(live.long_store)
        self.assertFalse((self.root / 'live-memory.sqlite3').exists())
        live.disconnect()
        self.assertIsNone(live.sim_store)
        self.assertIsNone(live.director.long)

    def test_with_long_memory_off_the_scenario_has_no_memory(self):
        live, told = self.play(long_memory=False)
        self.assertIsNone(live.sim_store)
        self.assertFalse([kind for _, kind, _ in told if kind in MEMORY_KINDS])
        self.assertFalse([c for _, c in self.contexts if any(m['about'] != 'this_live' for m in c.get('memory', []))])

    def test_scenario_memory_is_validated(self):
        scenario = next(s for s in examples() if s['name'].startswith('06'))
        self.assertEqual(len(validate(scenario)['memory']), 6)
        self.assertNotIn('memory', validate(examples()[0]))
        for bad in ([dict(scope='viewer', text='x')], [dict(scope='episode', kind='fact', text='x')],
                    [dict(scope='self', text='')], [dict(scope='self', text='x')] * 51,
                    [dict(scope='self', text='x', days_ago=400)]):
            with self.assertRaises(ValueError, msg=bad):
                validate(dict(scenario, memory=bad))


if __name__ == '__main__':
    unittest.main()
