"""Silence guard, proactive planner, short-term memory, room games and topic policy."""
import json
from pathlib import Path
import tempfile
import threading
import time
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import main
from live_content import ContentBank, DEFAULTS
from live_context import LiveContextWindow
from live_proactive import (CachingVoice, KINDS, PollWindow, ProactivePlanner, QuizWindow, RoomStats,
                            TOPIC_KINDS, TopicPolicy, quiet_tier)
from tiktok_live import LiveComments


class Clock:
    def __init__(self, now=100.0):
        self.now = now

    def __call__(self):
        return self.now


class ContextWindowTests(unittest.TestCase):
    def test_keeps_only_the_four_newest_pairs(self):
        clock = Clock()
        window = LiveContextWindow(clock)
        for index in range(60):
            window.add(kind='comment', questions=[f'Câu hỏi số {index} về mèo'], answer='Trả lời ' * 80,
                       users=(f'u{index % 5}',), viewers=[f'V{index % 5}'])
            clock.now += 600  # time never expires a pair: only newer pairs push it out
        self.assertEqual(len(window), 4)
        recent = window.render()
        self.assertEqual([p['questions'] for p in recent],
                         [[f'Câu hỏi số {index} về mèo'] for index in range(56, 60)])
        self.assertTrue(all('ago' in pair for pair in recent))
        self.assertTrue(all(len(pair['answer']) <= LiveContextWindow.ANSWER_CHARS for pair in recent))
        window.resize(2)
        self.assertEqual(len(window.render()), 2)
        window.resize(6)
        for index in range(3):
            window.add(kind='comment', questions=[f'mới {index}'], answer='ok')
        self.assertEqual(len(window), 5)

    def test_question_endings_are_tracked_and_stripped(self):
        from live_context import ends_with_question, strip_closing_question
        window = LiveContextWindow(Clock())
        self.assertTrue(window.may_ask())
        window.add(kind='comment', questions=['a'], answer='Hay quá. Cậu thích gì nhỉ?')
        self.assertFalse(window.may_ask())
        self.assertEqual(window.asked_questions(), ['Cậu thích gì nhỉ?'])
        for _ in range(3):
            window.add(kind='comment', questions=['b'], answer='Ừ nè.')
        self.assertTrue(window.may_ask())
        self.assertTrue(ends_with_question('Thật á?!'))
        self.assertEqual(strip_closing_question('Hay đó. Còn cậu thì sao?'), 'Hay đó.')
        self.assertEqual(strip_closing_question('Thật á?'), 'Thật á?')

    def test_forget_and_clear(self):
        window = LiveContextWindow(Clock())
        first = window.add(kind='comment', questions=['a'], answer='b')
        self.assertTrue(window.forget(first))
        self.assertFalse(window.forget(first))
        self.assertIsNone(window.add(kind='comment', questions=['a'], answer='  '))


class PlannerTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.planner = ProactivePlanner(ContentBank(seed=7), self.clock)

    def run_turns(self, count, tier, ctx):
        kinds = []
        for _ in range(count):
            brief = self.planner.take(tier, ctx)
            self.assertTrue(brief['instruction'])
            self.assertTrue(brief['fallback'])
            self.planner.used_brief(brief)
            kinds.append(brief['kind'])
            self.clock.now += 12
        return kinds

    def test_opening_first_then_no_immediate_repeat_and_bounded_invites(self):
        ctx = dict(topic='game kinh dị', callback=None, viewers=5, live_s=600, character_name='Miu',
                   game_open=False, game_idle=True, revision=1)
        kinds = self.run_turns(80, 2, ctx)
        self.assertEqual(kinds[0], 'opening')
        for previous, current in zip(kinds[1:], kinds[2:]):
            if current != 'story':
                self.assertNotEqual(previous, current)
        invites = [KINDS.get(kind, (0, False))[1] for kind in kinds[1:]]
        self.assertFalse(any(all(invites[i:i + 3]) for i in range(len(invites) - 2)))
        self.assertGreaterEqual(len(set(kinds)), 6)

    def test_peek_is_stable_until_taken_or_expired(self):
        ctx = dict(topic='', callback=None, viewers=None, live_s=0, revision=1)
        first = self.planner.peek(1, ctx)
        self.assertEqual(self.planner.peek(1, ctx)['id'], first['id'])
        self.assertEqual(self.planner.take(1, ctx)['id'], first['id'])
        self.planner.used_brief(first)
        second = self.planner.peek(1, ctx)
        self.clock.now += 61
        self.assertNotEqual(self.planner.peek(1, ctx)['id'], second['id'])
        self.assertNotEqual(self.planner.peek(1, dict(ctx, revision=2))['id'], second['id'])

    def test_story_runs_in_episodes(self):
        planner = self.planner
        planner.opened = True
        planner.story = None
        briefs = [planner._brief('story', {}, 0) for _ in range(2)]
        planner.used_brief(briefs[0])
        third = planner._brief('story', {}, 0)
        self.assertEqual(briefs[0]['data']['episode'], 1)
        self.assertEqual(third['data']['episode'], 2)

    def test_operator_topic_opens_a_thread_and_keeps_on_it(self):
        ctx = dict(topic='', callback=None, viewers=5, live_s=600, character_name='Miu',
                   game_open=False, game_idle=True, revision=1)
        plain_kinds = self.run_turns(40, 2, ctx)
        self.assertFalse(set(TOPIC_KINDS) & set(plain_kinds))
        self.planner.reset()
        self.planner.opened = True
        topic = dict(ctx, live_topic='ẩm thực Hà Nội')
        kinds = []
        for index in range(18):
            brief = self.planner.take(2, topic)
            self.assertIn('ẩm thực Hà Nội', brief['instruction'])
            self.planner.used_brief(brief, f'Câu số {index} về phở.')
            kinds.append(brief['kind'])
            self.clock.now += 12
        self.assertEqual(set(kinds), set(TOPIC_KINDS))  # nothing but the topic while nobody comments
        self.assertEqual(kinds[0], 'topic_open')
        self.assertEqual(kinds[1], 'topic_continue')
        self.assertEqual(kinds.count('topic_open'), 3)  # a new thread every TOPIC_THREAD_LINES lines
        self.assertEqual([i for i, k in enumerate(kinds) if k == 'topic_open'], [0, 6, 12])
        self.assertIn('topic_question', kinds)
        for x, y in zip(kinds, kinds[1:]):
            self.assertFalse(x == y == 'topic_question')
        # a continuation quotes what was just said and goes on from it
        self.planner.used_brief(self.planner.take(2, topic), 'Hôm đó Miu ăn bún chả ở phố cổ.')
        brief = self.planner.take(2, topic)
        self.assertEqual(brief['kind'], 'topic_continue')
        self.assertIn('bún chả', brief['instruction'])
        self.assertIn('chưa có bình luận', brief['instruction'])

    def test_topic_thread_resumes_after_a_comment(self):
        topic = dict(live_topic='game kinh dị', character_name='Miu')
        self.planner.opened = True
        self.planner.used_brief(self.planner.take(2, topic), 'Miu từng chơi một game kinh dị lúc nửa đêm.')
        self.planner.comment_heard()
        brief = self.planner.take(2, topic)
        self.assertEqual(brief['kind'], 'topic_continue')
        self.assertIn('quay lại câu chuyện', brief['instruction'])
        self.planner.used_brief(brief, 'Rồi đèn trong phòng tự tắt.')
        self.assertNotIn('quay lại câu chuyện', self.planner.take(2, topic)['instruction'])

    def test_topic_threads_change_angle_and_fallback(self):
        ctx = dict(live_topic='game kinh dị', character_name='Miu')
        angles, lines = [], []
        for _ in range(6):
            brief = self.planner._brief('topic_open', ctx, 0)
            self.planner.used_brief(brief, 'mở')
            angles.append(brief['data']['angle'])
            lines.append(brief['fallback'])
        self.assertEqual(len(set(angles)), 6)
        self.assertEqual(len(set(lines)), 6)

    def test_stories_and_openings_do_not_repeat_across_sessions(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            stories = [dict(title=f'Truyện {i}', episodes=['một', 'hai']) for i in range(4)]
            (root / 'stories.json').write_text(json.dumps(stories, ensure_ascii=False), encoding='utf-8')
            (root / 'openings.json').write_text(json.dumps([f'Chào {i} {{name}}' for i in range(3)],
                                                           ensure_ascii=False), encoding='utf-8')
            titles, openings = [], []
            for _ in range(4):  # four LIVE sessions, each with a new bank read from disk
                planner = ProactivePlanner(ContentBank(root), Clock())
                opening = planner._brief('opening', dict(character_name='Lan'), 0)
                self.assertIn('Lan', opening['fallback'])
                planner.used_brief(opening)
                openings.append(opening['fallback'])
                brief = planner._brief('story', {}, 0)
                planner.used_brief(brief)
                titles.append(brief['data']['title'])
            self.assertEqual(sorted(titles), [f'Truyện {i}' for i in range(4)])
            self.assertEqual(len(set(openings[:3])), 3)
            self.assertNotEqual(openings[3], openings[2])  # a new round never starts with the last one
            # every story told was removed from stories.json and kept in stories-used.json
            self.assertEqual(json.loads((root / 'stories.json').read_text(encoding='utf-8')), [])
            used = json.loads((root / 'stories-used.json').read_text(encoding='utf-8'))
            self.assertEqual(sorted(item['title'] for item in used), [f'Truyện {i}' for i in range(4)])
            self.assertTrue(all(item['used_at'] for item in used))
            # with no story left the bank still loads empty (no old defaults) and stories give way
            bank = ContentBank(root)
            self.assertEqual(bank.errors, [])
            self.assertEqual(bank.get('stories'), [])
            planner = ProactivePlanner(bank, Clock())
            self.assertEqual(planner._brief('story', {}, 0)['kind'], 'persona_bit')
            planner.opened = True
            ctx = dict(topic='', callback=None, viewers=5, live_s=600, character_name='Miu',
                       game_open=False, game_idle=True, revision=1)
            for _ in range(30):
                brief = planner.take(4, ctx)
                self.assertNotEqual(brief['kind'], 'story')
                planner.used_brief(brief)

    def test_a_story_keeps_its_episodes_after_removal(self):
        bank = ContentBank(seed=3)
        planner = ProactivePlanner(bank, Clock())
        count = len(bank.get('stories'))
        first = planner._brief('story', {}, 0)
        planner.used_brief(first)
        self.assertEqual(len(bank.get('stories')), count - 1)
        second = planner._brief('story', {}, 0)
        self.assertEqual((second['data']['title'], second['data']['episode']), (first['data']['title'], 2))
        self.assertNotIn(first['data']['title'], [item['title'] for item in bank.get('stories')])

    def test_tiers(self):
        self.assertEqual(quiet_tier(5), 1)
        self.assertEqual(quiet_tier(45), 2)
        self.assertEqual(quiet_tier(120), 3)
        self.assertEqual(quiet_tier(400), 4)
        self.assertEqual(quiet_tier(5, viewers=0), 4)


class RoomGameTests(unittest.TestCase):
    def test_poll_counts_last_ballot_per_viewer(self):
        clock = Clock()
        poll = PollWindow(clock)
        poll.open('Mèo hay chó?', ['mèo', 'chó'], duration=20)
        self.assertTrue(poll.offer('a', '1'))
        self.assertTrue(poll.offer('a', 'chó'))
        self.assertTrue(poll.offer('b', '2'))
        self.assertTrue(poll.offer('c', 'Mèo'))
        self.assertFalse(poll.offer('d', 'mình thích cả hai'))
        self.assertIsNone(poll.close_due())
        clock.now += 21
        self.assertEqual(poll.close_due()['votes'], [1, 2])

    def test_quiz_first_correct_answer_wins(self):
        clock = Clock()
        quiz = QuizWindow(clock)
        quiz.open('Con gì đầu dê mình ốc?', ['con dốc', 'dốc'])
        self.assertTrue(quiz.offer('An', 'con bò'))
        self.assertTrue(quiz.offer('Bình', 'là con DỐC đó'))
        result = quiz.close_due()
        self.assertEqual(result['winner'], 'Bình')
        self.assertEqual(result['guesses'], 2)

    def test_room_tempo_and_like_milestones(self):
        clock = Clock()
        stats = RoomStats(clock)
        stats.set_viewers(10)
        self.assertEqual(stats.tempo(), 'NORMAL')
        clock.now += 31
        self.assertEqual(stats.tempo(), 'QUIET')
        for _ in range(7):
            stats.comment()
        self.assertEqual(stats.tempo(), 'BUSY')
        stats.set_likes(1200)
        self.assertEqual(stats.like_milestone(), 1000)
        self.assertIsNone(stats.like_milestone())


class PolicyTests(unittest.TestCase):
    def test_sensitive_topics_without_common_false_positives(self):
        policy = TopicPolicy()
        self.assertEqual(policy.classify('Bạn nghĩ gì về bầu cử?'), 'politics')
        self.assertEqual(policy.classify('cho xin zalo'), 'off_platform')
        self.assertEqual(policy.classify('Nhà cái nào uy tín'), 'gambling')
        for text in ('Từ từ thôi Miu', 'Mệt muốn chết', 'Chinh phục game này chưa', 'Tối nay ăn gì'):
            self.assertIsNone(policy.classify(text), text)
        self.assertTrue(TopicPolicy.solicits_gifts('Mọi người nhớ tặng quà cho Miu nha'))
        self.assertFalse(TopicPolicy.solicits_gifts('Cảm ơn Chi đã tặng 3 Hoa'))

    def test_content_files_are_created_and_invalid_files_fall_back(self):
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            bank = ContentBank(root)
            self.assertTrue((root / 'quiz.json').exists())
            (root / 'quiz.json').write_text('[]', encoding='utf-8')
            bank.load()
            self.assertIn('quiz', bank.errors)
            self.assertEqual(bank.get('quiz'), DEFAULTS['quiz'])

    def test_caching_voice_replays_fixed_lines(self):
        engine = Mock()
        engine.synthesize.side_effect = lambda text: iter([text.encode()])
        voice = CachingVoice(engine)
        voice.remember(['Hừm'])
        self.assertEqual(list(voice.synthesize('Hừm')), ['Hừm'.encode()])
        self.assertEqual(list(voice.synthesize('Hừm')), ['Hừm'.encode()])
        self.assertEqual(engine.synthesize.call_count, 1)
        list(voice.synthesize('khác'))
        list(voice.synthesize('khác'))
        self.assertEqual(engine.synthesize.call_count, 3)


class QuietRoomSimulationTests(unittest.TestCase):
    """Acceptance: a 30-minute room with no comments never stays silent for more than 8 s."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clock = Clock()
        self.live = LiveComments(self.root / 'live.json', clock=self.clock, upgraded=True)
        self.addCleanup(self.live.close)
        self.live.configure({'proactive_live': True})
        self.live._state(self.live.generation, 'connected', 'Replay', 'room')
        self.client = Mock()
        self.spoken = []

        def chat(**kwargs):
            context = json.loads(kwargs['messages'][-1]['content'])
            kind = context.get('proactive', {}).get('kind', 'comment')
            return {'message': {'content': json.dumps({
                'action': 'SPEAK', 'spoken_text': f'Câu {kind} số {len(self.spoken)}.', 'emotion': 'happy',
                'addressed_event_ids': [e['id'] for e in context['events']]})}}

        def speak(voice, text, cancel, cue=None, **_):
            started = self.clock.now
            self.clock.now += max(1.5, len(text) / 14)  # about 14 characters per second
            self.spoken.append((started, self.clock.now, text))
            return True

        self.client.chat.side_effect = chat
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

    def test_thirty_quiet_minutes(self):
        cancel, gate = threading.Event(), threading.Lock()
        end = self.clock.now + 1800
        while self.clock.now < end:
            if not main.answer_live_comment(self.client, None, Mock(), self.live, cancel, gate):
                self.clock.now += .25
            self.live.game_tick()
        gaps = [b[0] - a[1] for a, b in zip(self.spoken, self.spoken[1:])]
        self.assertGreater(len(self.spoken), 100)
        self.assertLessEqual(max(gaps), 8)
        kinds = {text.split()[1] for _, _, text in self.spoken}
        self.assertGreaterEqual(len(kinds), 6)
        self.assertEqual(self.live.director.memory.comment_pairs(), [])


if __name__ == '__main__':
    unittest.main()


class ControlRoomHttpTests(unittest.TestCase):
    def test_stage_page_control_room_stream_and_operator_actions(self):
        import shutil
        from urllib.error import HTTPError
        from urllib.request import Request, urlopen
        from avatar_3d import AvatarServer
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        shutil.copytree(Path(__file__).resolve().parent / 'avatar_web', root / 'avatar_web',
                        ignore=shutil.ignore_patterns('vendor', 'models'))
        clock = Clock()
        live = LiveComments(root / 'data/live.json', clock=clock, upgraded=True)
        self.addCleanup(live.close)
        live._state(live.generation, 'connected', 'Replay', 'room')
        ui = SimpleNamespace(live_comments=live, is_ready=True, emit=Mock())
        server = AvatarServer(ui, root=root)
        self.addCleanup(server.close)
        base = f'http://127.0.0.1:{server.http.server_port}'

        def post(data):
            request = Request(base + '/api/live', data=json.dumps(data).encode(),
                              headers={'X-Avatar-Token': server.token, 'Origin': base})
            with urlopen(request, timeout=3) as response:
                return json.load(response)

        with urlopen(base + '/stage.html?comments=1', timeout=3) as response:
            page = response.read().decode()
        self.assertIn('class="stage-mode stage-comments"', page)
        self.assertIn('/stage.mjs', page)
        with urlopen(base + '/control.html', timeout=3) as response:
            self.assertIn('Phòng điều khiển', response.read().decode())
        with self.assertRaises(HTTPError):
            urlopen(base + '/api/live/events?token=wrong', timeout=3)
        with urlopen(base + '/api/live/events?token=' + server.token, timeout=3) as stream:
            line = stream.readline().decode()
            self.assertTrue(line.startswith('data: '))
            self.assertIn('silence_s', json.loads(line[6:])['director'])

        comment = live.receive('1', 'An', 'Chào Miu!')
        data = post(dict(action='skip', id=comment))
        self.assertEqual(data['pending'], 0)
        self.assertEqual(post(dict(action='say', text='Cảm ơn mọi người nhé'))['director']['decisions'][-1]['reason'], 'say')
        spoken = live.take()
        self.assertEqual(spoken['_brief']['kind'], 'say')
        live.finish(spoken, 'replied', 'Cảm ơn mọi người nhiều nha!')
        self.assertEqual(list(live.director.memory.proactive)[-1]['kind'], 'say')
        post(dict(action='brb'))
        self.assertEqual(live.snapshot()['director']['mode'], 'BRB')
        post(dict(action='back'))
        self.assertEqual(live.take()['_brief']['kind'], 'back')
        post(dict(action='segment', kind='quiz'))
        with urlopen(base + '/api/live/overlay', timeout=3) as response:
            self.assertIn('segment', json.load(response))
        saved = post(dict(action='save', settings=dict(silence_after=5, max_silence=9)))
        self.assertEqual(saved['settings']['silence_after'], 5)
        self.assertEqual(live.director.silence_after, 5)
        with self.assertRaises(HTTPError):
            post(dict(action='save', settings=dict(silence_after=10, max_silence=9)))
        request = Request(base + '/api/open-dialog', data=json.dumps(dict(name='voice')).encode(),
                          headers={'X-Avatar-Token': server.token, 'Origin': base})
        with urlopen(request, timeout=3):
            pass
        ui.emit.assert_any_call('open_dialog', 'voice')


class SpeechCommentBubbleTests(unittest.TestCase):
    """The bubble shows the answered comment for the whole turn and fades only before it ends."""

    def test_bubble_spans_the_turn_and_fades_on_the_last_sentence(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        clock = Clock()
        live = LiveComments(root / 'live.json', clock=clock, upgraded=True)
        self.addCleanup(live.close)
        live._state(live.generation, 'connected', 'Replay', 'room')
        events = []
        client = Mock()

        def chat(**kwargs):
            context = json.loads(kwargs['messages'][-1]['content'])
            return {'message': {'content': json.dumps({
                'action': 'SPEAK', 'spoken_text': 'Câu một nè. Câu hai nè. Câu ba nè.', 'emotion': 'happy',
                'addressed_event_ids': [e['id'] for e in context['events']]})}}

        def play(chunks, cancel, visual=None, on_start=None, *, finish_started=False, on_tail=None, tail_seconds=.45):
            self.assertEqual(tail_seconds, 2.0)
            on_start()
            if on_tail:
                on_tail()
            return True

        client.chat.side_effect = chat
        voice = Mock()
        voice.synthesize.return_value = iter(())
        with patch('main.CHAT_SETTINGS', SimpleNamespace(snapshot=lambda: {'role': '', 'style': ''})), \
             patch('main.MODEL_RESOLVER', SimpleNamespace(resolve=lambda *_: 'm')), \
             patch('main.notify', side_effect=lambda kind, value: events.append((kind, value))), \
             patch('main.response_log.LOG_PATH', root / 'r.jsonl'), \
             patch('audio_playback.play_stream', side_effect=play):
            live.receive('1', 'An', 'Miu ơi kể chuyện đi', 'c1')
            clock.now += 2
            self.assertTrue(main.answer_live_comment(client, voice, Mock(), live, threading.Event(), threading.Lock()))
        bubble = [(k, v) for k, v in events if k in ('speech_comment', 'speech_comment_fade')]
        shown = [v for k, v in bubble if k == 'speech_comment']
        self.assertEqual(shown[0], [{'viewer': 'An', 'text': 'Miu ơi kể chuyện đi'}])
        self.assertIsNone(shown[-1])
        self.assertEqual(shown.count(None), 1)           # cleared once, when the turn ends
        fades = [i for i, (k, _) in enumerate(bubble) if k == 'speech_comment_fade']
        self.assertEqual(len(fades), 1)                  # only the final sentence fades
        self.assertEqual(bubble[-1], ('speech_comment', None))
        self.assertLess(fades[0], len(bubble) - 1)


class SpeakWithoutBubbleTests(unittest.TestCase):
    def test_speech_unrelated_to_the_comment_shows_no_bubble(self):
        events, tails = [], []
        cancel = SimpleNamespace(is_set=lambda: False, speech_comment=[{'viewer': 'An', 'text': 'x'}],
                                 speech_fade_on_tail=True)
        voice = Mock()
        voice.synthesize.return_value = iter(())

        def play(chunks, cancel, visual=None, on_start=None, *, finish_started=False, on_tail=None, tail_seconds=.45):
            on_start()
            tails.append(on_tail)
            return True

        with patch('main.notify', side_effect=lambda kind, value='': events.append((kind, value))), \
             patch('audio_playback.play_stream', side_effect=play):
            self.assertTrue(main.speak(voice, 'Hừm…', cancel, show_comment=False))
            self.assertTrue(main.speak(voice, 'Đây là lời đáp.', cancel))
        shown = [v for k, v in events if k == 'speech_comment']
        self.assertEqual(shown, [[{'viewer': 'An', 'text': 'x'}]])  # only the real answer shows it
        self.assertIsNone(tails[0])
        self.assertIsNotNone(tails[1])
