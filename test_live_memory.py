"""M8.1: the session ledger and repeat guard, alone and through the director/speech worker."""
import copy
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import main
from live_content import DEFAULTS
from live_director import LiveDirector
from live_memory import RepeatGuard, closing_question, jaccard, question_terms, words
from tiktok_live import LiveComments


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


def guard(clock=None, **settings):
    return RepeatGuard(clock or Clock(), DEFAULTS['interjections'], **settings)


def similar_questions(a, b):
    ta, tb = question_terms(a), question_terms(b)
    if len(ta) < 2 or len(tb) < 2:
        return words(a) == words(b)
    return jaccard(ta, tb) >= .6


class QuestionTests(unittest.TestCase):
    def test_a_rephrased_question_is_recognised_and_cut(self):
        clock = Clock()
        g = guard(clock)
        g.record('comment', 'Trà sữa ngon thật. Mọi người thích trà sữa vị gì nhất?', users=['u1'])
        clock.now += 60
        text = 'Miu cũng vậy đó. Cả nhà thích trà sữa vị gì nhất vậy?'
        self.assertTrue(g.repeated_question(text))
        polished, flags = g.polish(text)
        self.assertEqual(polished, 'Miu cũng vậy đó.')
        self.assertTrue(flags['question_cut'])
        # A different question stays.
        self.assertEqual(g.polish('Hay quá. Hôm nay mọi người học bài chưa?')[0],
                         'Hay quá. Hôm nay mọi người học bài chưa?')

    def test_cooldown_for_the_room_and_whole_session_for_the_same_viewer(self):
        clock = Clock()
        g = guard(clock)
        g.record('comment', 'Vui ghê. Bạn thích trà sữa vị gì nhất?', users=['u1'])
        clock.now += 21 * 60
        question = 'Còn bạn thích trà sữa vị gì nhất?'
        self.assertFalse(g.repeated_question(question, users=['u2']))
        self.assertTrue(g.repeated_question(question, users=['u1']))

    def test_already_asked_lists_session_questions_closest_first(self):
        clock = Clock()
        g = guard(clock)
        for text in ('A nha. Mọi người đang học lớp mấy?', 'B nha. Hôm nay ai đi làm muộn?',
                     'C nha. Mọi người thích nuôi mèo hay chó?', 'D nha. Tối nay ăn món gì?',
                     'E nha. Ai đang nghe nhạc không?', 'F nha. Bạn có hay đọc truyện tranh không?'):
            g.record('idle', text)
            clock.now += 30
        asked = g.asked_list('Miu ơi nuôi mèo có vui không')
        self.assertEqual(asked[0], 'Mọi người thích nuôi mèo hay chó?')
        self.assertEqual(len(asked), 6)  # older than the four-pair window, still remembered


class PhraseTests(unittest.TestCase):
    def test_third_interjection_opener_in_ten_lines_is_cut(self):
        g = guard()
        g.record('comment', 'Ôi trời, câu này hay thật đó.')
        g.record('comment', 'Ôi trời, Miu cười muốn xỉu luôn.')
        self.assertIn('ôi trời', g.avoid_phrases())
        text, flags = g.polish('Ôi trời, hôm nay mưa to quá trời luôn.')
        self.assertEqual(text, 'Hôm nay mưa to quá trời luôn.')
        self.assertEqual(flags['phrase_cut'], 1)
        # An ordinary opener is listed but never cut out of the sentence.
        g.record('comment', 'Câu này làm Miu nhớ nhà ghê.')
        g.record('comment', 'Câu này đúng là khó thật.')
        self.assertIn('câu này', g.banned_phrases())
        self.assertEqual(g.polish('Câu này để Miu nghĩ chút đã.')[0], 'Câu này để Miu nghĩ chút đã.')

    def test_window_slides_and_short_interjections_only_count_at_the_start(self):
        g = guard()
        g.record('comment', 'Ơ, vui ghê luôn đó nha.')
        g.record('comment', 'Bạn nói ơ là sao ta?')  # "ơ" mid-line is not an interjection here
        self.assertEqual(g.phrase_counts()['ơ'], 1)
        g.record('comment', 'Ơ, lại gặp bạn rồi nè.')
        for index in range(9):
            g.record('comment', f'Dòng số {index} khác hẳn mấy dòng trước.')
        self.assertNotIn('ơ', g.banned_phrases())

    def test_templates_do_not_count(self):
        g = guard()
        for _ in range(4):
            g.record('join', 'Chào An, mừng bạn đến với livestream!')
        self.assertEqual(g.banned_phrases(), [])


class TopicTests(unittest.TestCase):
    def test_topic_rests_after_three_of_six_lines_then_returns(self):
        clock = Clock()
        g = guard(clock)
        for text in ('Miu mê trà sữa lắm.', 'Hôm qua Miu lại uống trà sữa.', 'Nói chung trà sữa là chân ái.'):
            g.record('idle', text, names=['Miu'])
            clock.now += 20
        self.assertEqual(len(g.saturated()), 1)
        self.assertIn('trà sữa', g.saturated()[0])
        self.assertTrue(g.touches_resting('kể chuyện trà sữa đi'))
        # When the viewer asks about it, it is not listed as forbidden.
        self.assertEqual(g.saturated(prompt='Miu uống trà sữa gì hôm nay?'), [])
        clock.now += 5 * 60
        self.assertEqual(g.saturated(), [])
        # Mentions before the rest do not count again.
        g.record('idle', 'Trà sữa thì để mai tính tiếp.', names=['Miu'])
        self.assertEqual(g.saturated(), [])

    def test_topics_the_viewer_brought_up_are_not_counted(self):
        g = guard()
        for _ in range(4):
            g.record('comment', 'Trà sữa trân châu đường đen ngon nhất luôn!', prompt='Miu thích trà sữa trân châu không?')
        self.assertNotIn('tra sua', ' '.join(g.resting))

    def test_operator_can_release_a_topic_or_question(self):
        clock = Clock()
        g = guard(clock)
        for text in ('Miu mê trà sữa lắm.', 'Uống trà sữa xong rồi nè.', 'Lại trà sữa nữa rồi.'):
            g.record('idle', text)
        topic = g.saturated()[0]
        self.assertTrue(g.forget('topic', topic))
        self.assertEqual(g.saturated(), [])
        g.record('idle', 'Vui quá. Mọi người thích mèo hay chó?')
        clock.now += 1
        self.assertTrue(g.forget('question', 'Mọi người thích mèo hay chó?'))
        self.assertFalse(g.repeated_question('Ừ. Mọi người thích mèo hay chó?'))


class DuplicateTests(unittest.TestCase):
    def test_near_copies_are_found(self):
        g = guard()
        g.record('comment', 'Hôm nay Miu kể chuyện con mèo nhà hàng xóm trèo lên mái nhà rồi không xuống được.')
        self.assertTrue(g.duplicate_of('Hôm nay Miu kể chuyện con mèo nhà hàng xóm trèo lên mái nhà rồi không xuống được nha.'))
        self.assertFalse(g.duplicate_of('Con chó nhà Miu thì chỉ thích ngủ cả ngày thôi.'))
        g.record('comment', 'Hay quá đi!')
        self.assertTrue(g.duplicate_of('Hay quá đi'))
        self.assertFalse(g.duplicate_of('Hay quá trời'))


class DirectorContextTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.director = LiveDirector(clock=self.clock)

    def say(self, text, comment='Miu ơi', user='u1', viewer='An'):
        row = dict(kind='comment', _batch=[dict(_user=user, viewer=viewer, comment=comment, _at=self.clock.now)])
        self.director.delivered(row, 'replied', text)
        self.clock.now += 20

    def test_context_carries_session_avoid_lists_within_budget(self):
        self.say('Ôi trời, vui ghê. Bạn đang học lớp mấy?')
        self.say('Ôi trời, trà sữa ngon thật.')
        self.say('Miu mê trà sữa lắm.')
        self.say('Hôm qua Miu uống trà sữa.')
        for index in range(5):
            self.say(f'Chuyện số {index} của Miu khác hẳn.', comment=f'Bình luận {index}')
        context = self.director.context([dict(_user='u9', viewer='Bảo', comment='Miu đang làm gì đó', _at=self.clock.now)])
        self.assertNotIn('avoid_openers', context)
        self.assertIn('ôi trời', context['avoid_phrases'])
        self.assertIn('Bạn đang học lớp mấy?', context['already_asked'])  # older than the four pairs
        self.assertEqual(len(context['recent']), 4)
        self.assertTrue(any('trà sữa' in topic for topic in context['saturated_topics']))
        extra = {k: context[k] for k in ('avoid_phrases', 'already_asked', 'saturated_topics')}
        self.assertLessEqual(len(json.dumps(extra, ensure_ascii=False)), 900)

    def test_polish_and_reset(self):
        self.say('Hay đó. Bạn đang học lớp mấy?')
        for index in range(3):  # the older one-question-in-three rule now allows a question
            self.say(f'Câu kể số {index} thôi.', comment=f'c{index}')
        row = dict(kind='comment', _batch=[dict(_user='u1', viewer='An', comment='hi', _at=self.clock.now)])
        text, move, flags = self.director.polish('Ừ ha. Mà bạn đang học lớp mấy vậy?', 'ask_back', row)
        self.assertEqual((text, move, flags['question_cut']), ('Ừ ha.', 'answer', True))
        self.assertIn('guard', self.director.snapshot())
        self.director.reset(keep_memory=True)
        self.assertEqual(len(self.director.guard.ledger), 4)
        self.director.reset()
        self.assertEqual(len(self.director.guard.ledger), 0)

    def test_preview_copy_is_independent(self):
        self.say('Một câu đã nói rồi.')
        projected = copy.deepcopy(self.director)
        projected.delivered(dict(kind='idle', _brief={}), 'replied', 'Câu chỉ có trong bản xem trước.')
        self.assertEqual(len(self.director.guard.ledger), 1)
        self.assertEqual(len(projected.guard.ledger), 2)


class RepetitiveModelSimulationTests(unittest.TestCase):
    """Acceptance (M8.1): 30 minutes of a model that keeps repeating itself.

    The fake model always opens with "Ôi trời", always closes with the same food question and
    sometimes returns its previous line word for word. It only obeys ``saturated_topics`` and
    ``do_not_repeat``. The guard must keep the spoken result within the M8.1 limits.
    """
    MIDDLES = ['Hôm nay Miu thấy vui cực kỳ.', 'Sáng nay Miu dậy sớm lắm đó.', 'Bên ngoài trời đang mưa lất phất.',
               'Tối qua Miu thức khuya chút xíu.', 'Câu chuyện này làm Miu nhớ hồi xưa.',
               'Nghe kể vậy Miu tò mò ghê.', 'Có khi Miu cũng nên thử xem.', 'Chắc Miu phải ghi lại mới được.',
               'Thật ra Miu nghĩ khác một chút.', 'Đúng là chuyện lạ có thật.', 'Tự nhiên Miu muốn đi dạo ghê.',
               'Giọng Miu hôm nay hơi khàn nè.']
    TAILS = ['Gió thổi mát rượi luôn.', 'Mèo nhà bên kêu inh ỏi.', 'Đèn phòng vừa nhấp nháy.',
             'Bàn phím kêu lạch cạch.', 'Cốc nước sắp cạn rồi.', 'Bản nhạc nền đổi bài.', 'Màn hình hơi lóa.']
    THIRDS = ['Ngày mai chắc nắng đẹp.', 'Tuần này trôi nhanh thật.', 'Sách mới vừa giao tới.',
              'Cây xương rồng ra hoa.', 'Bánh quy hết sạch hộp.', 'Áo khoác treo sau cửa.', 'Đồng hồ chạy chậm năm phút.',
              'Quạt trần quay vù vù.', 'Lịch tháng sau kín chỗ.', 'Bút chì gãy ngòi.', 'Rèm cửa màu xanh lá.']
    QUESTIONS = ['Mọi người thích ăn món gì nhất?', 'Cả nhà thích ăn món gì nhất vậy?']
    COMMENTS = ['Miu ơi hôm nay vui không', 'Mình mới đi học về', 'Miu có nuôi mèo không',
                'Trời nóng quá', 'Miu hát bài gì đi', 'Hôm nay mình được điểm cao', 'Miu ngủ lúc mấy giờ',
                'Chào Miu nha', 'Mình đang ăn cơm', 'Miu thích màu gì']

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clock = Clock(100.0)
        self.live = LiveComments(self.root / 'live.json', clock=self.clock, upgraded=True)
        self.addCleanup(self.live.close)
        self.live.configure({'proactive_live': True, 'read_comment': False})
        self.live._state(self.live.generation, 'connected', 'Replay', 'room')
        self.client = Mock()
        self.calls = 0
        self.retries = 0

        def chat(**kwargs):
            context = json.loads(kwargs['messages'][-1]['content'])
            self.calls += 1
            ids = [e['id'] for e in context['events']]
            lines = self.live.director.guard.ledger.guarded()
            if 'do_not_repeat' in context:
                self.retries += 1
            elif self.calls % 7 == 0 and lines:
                text = lines[-1]['text']  # word for word what was said last
                return {'message': {'content': json.dumps({'action': 'SPEAK', 'spoken_text': text,
                                                           'emotion': 'happy', 'addressed_event_ids': ids})}}
            middle = self.MIDDLES[self.calls % len(self.MIDDLES)]
            tail = self.TAILS[self.calls % len(self.TAILS)] + ' ' + self.THIRDS[self.calls % len(self.THIRDS)]
            resting = ' '.join(context.get('saturated_topics', []))
            topic = '' if 'trà sữa' in resting else ' Nhắc mới nhớ, Miu mê trà sữa trân châu lắm.'
            question = self.QUESTIONS[self.calls % 2]
            text = f'Ôi trời, {middle} {tail}{topic} {question}'
            return {'message': {'content': json.dumps({'action': 'SPEAK', 'spoken_text': text,
                                                       'emotion': 'happy', 'addressed_event_ids': ids})}}

        def speak(voice, text, cancel, cue=None, **_):
            self.clock.now += max(1.5, len(text) / 14)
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

    def test_thirty_minutes_without_repeats(self):
        # Fixed seed for the content bank: seed 6 used to put a word-for-word repeat on a quiz result.
        self.live.director.content.random.seed(6)
        cancel, gate = threading.Event(), threading.Lock()
        start = self.clock.now
        end = start + 1800
        next_comment, index, turns = start + 15, 0, 0
        while self.clock.now < end:
            turns += 1
            self.assertLess(turns, 50000, 'the worker stopped advancing the clock (silent loop)')
            if self.clock.now >= next_comment:
                user = str(index % 8)
                self.live.receive(user, f'Bạn{user}', self.COMMENTS[index % len(self.COMMENTS)], f'm{index}',
                                  platform_id=user)
                index += 1
                next_comment = self.clock.now + 25
            if not main.answer_live_comment(self.client, None, Mock(), self.live, cancel, gate):
                self.clock.now += .25
            self.live.game_tick()
        lines = self.live.director.guard.ledger.guarded()
        comments = [e for e in lines if e['kind'] == 'comment']
        self.assertGreater(len(lines), 80)
        self.assertGreater(len(comments), 30)
        self.assertGreater(self.retries, 0)  # a word-for-word repeat of a comment answer was re-planned

        # 1. No closing question repeated within 20 minutes.
        asked = [(e['at'], e['question']) for e in lines if e['question']]
        self.assertGreater(len(asked), 0)
        for i, (at_a, qa) in enumerate(asked):
            for at_b, qb in asked[i + 1:]:
                if at_b - at_a <= 20 * 60:
                    self.assertFalse(similar_questions(qa, qb), (qa, qb))

        # 2. No opener more than twice in any ten consecutive lines.
        openers = [' '.join(words(e['text'])[:2]) for e in lines]
        for i in range(len(openers)):
            window = openers[i:i + 10]
            for opener in set(window):
                self.assertLessEqual(window.count(opener), 2, (opener, i))

        # 3. The AI's pet topic in at most three of any six consecutive lines.
        mentions = ['trà sữa' in e['text'] for e in lines]
        self.assertTrue(any(mentions))
        for i in range(len(mentions)):
            self.assertLessEqual(sum(mentions[i:i + 6]), 3, i)

        # 4. No line spoken twice word for word within the duplicate window.
        texts = [e['text'] for e in lines]
        for i, text in enumerate(texts):
            self.assertNotIn(text, texts[max(0, i - 50):i], i)

    def test_a_model_stuck_on_one_line_never_leaves_the_room_silent(self):
        self.client.chat.side_effect = lambda **kwargs: {'message': {'content': json.dumps({
            'action': 'SPEAK', 'spoken_text': 'Miu kể chuyện con mèo trèo lên mái nhà rồi không xuống được.',
            'emotion': 'happy', 'addressed_event_ids': []})}}
        cancel, gate = threading.Event(), threading.Lock()
        end, turns = self.clock.now + 120, 0
        while self.clock.now < end:
            turns += 1
            self.assertLess(turns, 5000, 'silent loop')
            if not main.answer_live_comment(self.client, None, Mock(), self.live, cancel, gate):
                self.clock.now += .25
        lines = self.live.director.guard.ledger.guarded()
        self.assertGreater(len(lines), 5)
        gaps = [b['at'] - a['at'] for a, b in zip(lines, lines[1:])]
        self.assertLessEqual(max(gaps), 15)

    def test_a_result_announcement_that_repeats_the_last_line_uses_its_prepared_line(self):
        last = 'Hôm nay Miu thấy vui cực kỳ, gió ngoài cửa sổ thổi mát rượi luôn đó mọi người.'
        self.live.director.delivered(dict(kind='idle', _brief={}), 'replied', last)
        fallback = 'Hết giờ rồi nè, đáp án là con mèo đó!'
        row = dict(id='quiz-result', kind='idle', _brief=dict(
            kind='quiz_result', instruction='Hết giờ đoán câu đố. Công bố đáp án.', invite=False, fallback=fallback))
        with patch('main.plan_live_reply', return_value=(last, 'happy', 'answer')):
            outcome, spoken, _ = main._directed_turn(self.client, Mock(), self.live, row, threading.Event(), None)
        self.assertEqual(outcome, 'replied')
        self.assertEqual(spoken, fallback)


if __name__ == '__main__':
    unittest.main()
