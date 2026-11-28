"""M8.2: session notes, the on-disk short-term memory, and the background note merge."""
import copy
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from types import SimpleNamespace
from unittest.mock import Mock, patch

import main
from live_director import LiveDirector
from live_memory import MemoryJournal, SessionNotes
from tiktok_live import LiveComments


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


def comment(index, text, user='u1', viewer='Bảo', at=0.0):
    item = dict(id=f'c{index}', comment=text, _user=user, viewer=viewer, _at=at)
    return dict(id=f'c{index}', kind='comment', _batch=[item])


TALK = [('Miu thích trà sữa vị gì', 'Miu mê trà sữa khoai môn lắm. Ngọt vừa phải là ngon nhất.'),
        ('Hôm nay mình đi học về mệt quá', 'Đi học cả ngày chắc mệt lắm. Nghỉ ngơi chút nha.'),
        ('Miu có nuôi mèo không', 'Miu không nuôi mèo nhưng rất thích mèo. Mèo mướp dễ thương ghê.'),
        ('Trời nóng quá đi', 'Nóng thật đó, uống nước nhiều vào nha. Bật quạt cho mát.'),
        ('Miu ngủ lúc mấy giờ', 'Miu hay ngủ lúc nửa đêm. Hơi trễ một chút.'),
        ('Mình đang ăn cơm tối', 'Ăn cơm ngon miệng nha. Món gì vậy ta.')]


def talk(director, clock, pairs=TALK, start=0):
    for index, (question, answer) in enumerate(pairs, start):
        clock.now += 20
        director.delivered(comment(index, question, user=f'u{index}', viewer=f'Bạn{index}', at=clock.now),
                           'replied', answer)


class SessionNotesTests(unittest.TestCase):
    def setUp(self):
        self.clock = Clock()
        self.director = LiveDirector(self.clock, memory_pairs=4)

    def test_a_pair_that_falls_out_of_the_window_becomes_a_note(self):
        talk(self.director, self.clock, TALK[:4])
        self.assertEqual(self.director.notes.items, [])
        talk(self.director, self.clock, TALK[4:5], start=4)
        notes = self.director.notes.items
        self.assertEqual(len(notes), 1)
        self.assertEqual((notes[0]['kind'], notes[0]['raw']), ('said', True))
        self.assertIn('Bạn0', notes[0]['text'])
        self.assertIn('trà sữa vị gì', notes[0]['text'])
        self.assertIn('khoai môn', notes[0]['text'])
        self.assertNotIn('Ngọt vừa phải', notes[0]['text'])  # only the first sentence of the answer
        self.assertEqual(len(self.director.memory.pairs), 4)  # the window itself is unchanged

    def test_a_deflected_pair_leaves_no_note(self):
        row = comment(0, 'một câu bị chặn', at=self.clock.now)
        row['_batch'][0]['_deflect'] = 'harassment'
        self.director.delivered(row, 'replied', 'Mình nói chuyện khác nha.')
        talk(self.director, self.clock, TALK[:4], start=1)
        self.assertEqual(self.director.notes.items, [])

    def test_recall_only_relevant_notes_and_not_again_soon(self):
        talk(self.director, self.clock, TALK)  # the first two pairs became notes
        unrelated = self.director.context(comment(9, 'Miu thích màu gì')['_batch'])
        self.assertNotIn('memory', unrelated)
        row = comment(10, 'Trà sữa khoai môn có ngon không Miu', at=self.clock.now)
        context = self.director.context(row['_batch'])
        self.assertEqual([m['about'] for m in context['memory']], ['this_live'])
        self.assertIn('trà sữa', context['memory'][0]['text'])
        self.assertLessEqual(len(json.dumps(context['memory'], ensure_ascii=False)), 420)
        self.assertLessEqual(sum(len(m['text']) for m in context['memory']), 300)
        self.clock.now += 5
        self.director.delivered(row, 'replied', 'Ngon chứ, Miu nói rồi mà.')
        again = comment(11, 'Trà sữa khoai môn ở đâu ngon', at=self.clock.now)
        self.assertNotIn('memory', self.director.context(again['_batch']))  # used: rests 10 minutes
        self.clock.now += 601
        for index in range(3):  # and three lines
            self.director.delivered(comment(20 + index, f'Câu chuyện số {index}', at=self.clock.now),
                                    'replied', f'Ừ, chuyện số {index} nghe vui ghê.')
        self.assertIn('memory', self.director.context(again['_batch']))

    def test_a_proactive_line_gets_no_note_about_a_resting_topic(self):
        talk(self.director, self.clock)
        brief = dict(kind='story', instruction='Kể tiếp chuyện trà sữa khoai môn')
        self.assertIn('memory', self.director.context([], proactive=brief))
        for k, display in [('tra sua', 'trà sữa'), ('khoai mon', 'khoai môn')]:
            self.director.guard.resting[k] = dict(display=display, until=self.clock.now + 300)
        self.assertNotIn('memory', self.director.context([], proactive=brief))

    def test_merge_replaces_raw_lines_and_rejects_invented_notes(self):
        notes = SessionNotes(self.clock)
        for index, (question, answer) in enumerate(TALK[:5]):
            notes.add_pair(dict(at=self.clock.now + index, viewers=[f'Bạn{index}'], questions=[question],
                                answer=answer))
        job = notes.merge_job()
        self.assertEqual(len(job['ids']), 5)
        invented = [dict(kind='joke', text='Phòng gọi Miu là siêu sao bóng rổ')]
        self.assertFalse(notes.apply_merge(job, invented, skip=['Miu']))
        self.assertTrue(all(n['raw'] and n['merge_failed'] for n in notes.items))
        self.assertIsNone(notes.merge_job())  # a failed batch is not tried again

        notes = SessionNotes(self.clock)
        for index, (question, answer) in enumerate(TALK + TALK[:2]):  # eight lines: one full batch
            notes.add_pair(dict(at=self.clock.now + index, viewers=[f'Bạn{index}'], questions=[question],
                                answer=answer))
        notes.add_pair(dict(at=self.clock.now + 9, viewers=['Bạn9'], questions=['Câu sau cùng'], answer='Ừ.'))
        job = notes.merge_job()
        self.assertEqual(len(job['ids']), SessionNotes.MERGE_MAX)
        merged = [dict(kind='said', text='Đã bàn trà sữa khoai môn và chuyện nuôi mèo'),
                  dict(kind='viewer', text='Bạn1 đi học về mệt'),
                  dict(kind='loop', text='gọi http://example.com ngay')]  # unsafe: dropped
        self.assertTrue(notes.apply_merge(job, merged, allowed=lambda text: 'http' not in text))
        self.assertEqual([(n['kind'], n['raw']) for n in notes.items],
                         [('said', False), ('viewer', False), ('said', True)])
        notes.clear()
        self.assertFalse(notes.apply_merge(job, merged))  # stale after a clear

    def test_notes_are_capped(self):
        notes = SessionNotes(self.clock)
        for index in range(SessionNotes.LIMIT + 5):
            notes.add_pair(dict(at=index, viewers=['A'], questions=[f'câu {index}'], answer='ừ'))
        self.assertEqual(len(notes.items), SessionNotes.LIMIT)
        self.assertIn('câu 5', notes.items[0]['text'])


class JournalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clock = Clock(100.0)

    def open_live(self, username='kenh_miu', source='tiktok'):
        live = LiveComments(self.root / 'live.json', clock=self.clock, upgraded=True)
        self.addCleanup(live.close)
        live.configure({'username': username})
        live.source = source
        live._state(live.generation, 'connected', 'Replay', 'room-1')
        return live

    def rows(self, sql):
        db = sqlite3.connect(self.root / 'live-memory.sqlite3')
        try:
            return db.execute(sql).fetchall()
        finally:
            db.close()

    def test_a_restart_in_the_same_channel_still_blocks_an_earlier_question(self):
        live = self.open_live()
        director = live.director
        director.delivered(comment(0, 'Chào Miu', user='7001', at=self.clock.now), 'replied',
                           'Chào bạn nha. Mọi người thích trà sữa vị gì nhất?')
        talk(director, self.clock, start=1)
        for _ in range(3):  # make "trà sữa" rest
            self.clock.now += 10
            director.delivered(dict(id='i', kind='idle', _brief={}), 'replied',
                               'Miu lại nhớ trà sữa trân châu quá đi thôi.')
        self.assertTrue(any('trà sữa' in topic for topic in director.guard.saturated()))
        notes_before = [n['text'] for n in director.notes.items]
        self.assertTrue(notes_before)
        live.close()

        self.clock.now += 60  # the app restarts a minute later
        again = self.open_live()
        guard = again.director.guard
        self.assertEqual(len(guard.ledger), len(TALK) + 4)
        self.assertTrue(guard.repeated_question('Còn cả nhà thích trà sữa vị gì nhất vậy?'))
        self.assertTrue(guard.repeated_question('Thế bạn thích trà sữa vị gì?', users=['7001']))
        self.assertTrue(any('trà sữa' in topic for topic in guard.saturated()))
        self.assertEqual([n['text'] for n in again.director.notes.items], notes_before)
        self.assertTrue(again.snapshot()['director']['memory_saved'])

    def test_another_channel_or_a_simulation_starts_empty(self):
        live = self.open_live()
        live.director.delivered(comment(0, 'Chào', at=self.clock.now), 'replied', 'Mọi người ăn tối chưa?')
        live.close()
        other = self.open_live(username='kenh_khac')
        self.assertEqual(len(other.director.guard.ledger), 0)
        other.close()
        simulated = self.open_live(source='simulation')
        self.assertIsNone(simulated.director.journal)
        simulated.director.delivered(comment(1, 'Chào', at=self.clock.now), 'replied', 'Câu giả lập thôi nha.')
        texts = [row[0] for row in self.rows('SELECT text FROM spoken_ledger')]
        self.assertEqual(texts, ['Mọi người ăn tối chưa?'])

    def test_viewer_ids_are_not_stored_and_projection_never_writes(self):
        live = self.open_live()
        live.director.delivered(comment(0, 'Chào', user='6123456789', at=self.clock.now), 'replied',
                                'Chào bạn nha, hôm nay vui ghê.')
        projected = copy.deepcopy(live.director)
        self.assertIsNone(projected.journal)
        projected.delivered(comment(1, 'Chào', at=self.clock.now), 'replied', 'Dòng chỉ để xem trước.')
        rows = self.rows('SELECT text, meta_json FROM spoken_ledger')
        self.assertEqual([text for text, _ in rows], ['Chào bạn nha, hôm nay vui ghê.'])
        self.assertNotIn('6123456789', rows[0][1])

    def test_clear_short_term_and_reset_delete_the_saved_rows(self):
        live = self.open_live()
        talk(live.director, self.clock)
        self.assertTrue(self.rows('SELECT * FROM session_notes'))
        live.operator('clear_short_term', {})
        self.assertEqual(self.rows('SELECT * FROM spoken_ledger'), [])
        self.assertEqual(self.rows('SELECT * FROM session_notes'), [])
        self.assertEqual((len(live.director.guard.ledger), live.director.notes.items, len(live.director.memory)),
                         (0, [], 0))
        talk(live.director, self.clock)
        live.director.reset()  # e.g. a viewer typed !forgetme
        self.assertEqual(self.rows('SELECT * FROM spoken_ledger'), [])

    def test_operator_forgets_one_note(self):
        live = self.open_live()
        talk(live.director, self.clock)
        first = live.director.notes.items[0]
        live.operator('note_forget', {'note_id': first['id']})
        self.assertNotIn(first['text'], [row[0] for row in self.rows('SELECT text FROM session_notes')])
        with self.assertRaises(ValueError):
            live.operator('note_forget', {'note_id': first['id']})

    def test_rows_expire_after_the_resume_gap(self):
        wall = Clock(1_700_000_000.0)
        journal = MemoryJournal(self.root / 'live-memory.sqlite3', wall=wall)
        self.addCleanup(journal.close)
        binding = journal.bind('kenh', self.clock)
        director = LiveDirector(self.clock)
        director.journal = binding
        director.delivered(comment(0, 'Chào', at=self.clock.now), 'replied', 'Mọi người ăn tối chưa?')
        director.saw_name('Bảo')  # M8.4: viewer names live and expire with the session
        wall.now += 30
        state = journal.load('kenh')
        self.assertEqual([line['text'] for line in state['lines']], ['Mọi người ăn tối chưa?'])
        self.assertEqual(state['names'], ['Bảo'])
        self.assertAlmostEqual(state['lines'][0]['age_s'], 30, delta=1)
        wall.now += MemoryJournal.RESUME_GAP_S + 1
        self.assertEqual(journal.load('kenh'), dict(lines=[], notes=[], names=[]))
        self.assertEqual(journal.channels(), [])

    def test_a_broken_database_leaves_the_session_in_memory(self):
        (self.root / 'live-memory.sqlite3').write_bytes(b'not a database' * 100)
        live = self.open_live()
        self.assertIsNone(live.director.journal)
        live.director.delivered(comment(0, 'Chào', at=self.clock.now), 'replied', 'Mọi người ăn tối chưa?')
        self.assertEqual(len(live.director.guard.ledger), 1)
        self.assertFalse(live.snapshot()['director']['memory_saved'])


class MergeTests(unittest.TestCase):
    MERGED = json.dumps({'notes': [{'kind': 'said', 'text': 'Đã bàn trà sữa khoai môn và chuyện nuôi mèo'},
                                   {'kind': 'viewer', 'text': 'Bạn1 vừa đi học về mệt'}]}, ensure_ascii=False)

    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clock = Clock(100.0)
        self.live = LiveComments(self.root / 'live.json', clock=self.clock, upgraded=True)
        self.addCleanup(self.live.close)
        self.live.configure({'username': 'kenh_miu', 'proactive_live': True})
        self.live._state(self.live.generation, 'connected', 'Replay', 'room-1')
        talk(self.live.director, self.clock, TALK + TALK[:3], start=0)  # five raw notes
        self.clock.now += 40  # quiet tier 2
        self.client = Mock()
        for target, kwargs in [
            ('main.CHAT_SETTINGS', {'new': SimpleNamespace(snapshot=lambda: {'role': '', 'style': ''})}),
            ('main.MODEL_RESOLVER', {'new': SimpleNamespace(resolve=lambda *_: 'test-model')}),
        ]:
            patcher = patch(target, **kwargs)
            self.addCleanup(patcher.stop)
            patcher.start()

    def stream(self, text, pieces=4, on_chunk=None):
        self.closed = False
        size = max(1, len(text) // pieces + 1)

        def generate():
            try:
                for index in range(0, len(text), size):
                    if on_chunk:
                        on_chunk(index)
                    yield {'message': {'content': text[index:index + size]}}
            finally:
                self.closed = True
        return generate()

    def raw(self):
        return [n for n in self.live.director.notes.items if n['raw']]

    def test_quiet_room_merges_raw_lines_into_typed_notes(self):
        self.assertEqual(len(self.raw()), 5)
        self.client.chat.return_value = self.stream(self.MERGED)
        job = self.live.notes_job()
        self.assertEqual(main.merge_session_notes(self.client, self.live, job), 'merged')
        kwargs = self.client.chat.call_args.kwargs
        self.assertTrue(kwargs['stream'])
        self.assertEqual(kwargs['options']['num_predict'], 200)
        self.assertEqual(len(json.loads(kwargs['messages'][1]['content'])['lines']), 5)
        self.assertEqual(self.raw(), [])
        self.assertEqual([n['kind'] for n in self.live.director.notes.items], ['said', 'viewer'])
        saved = sqlite3.connect(self.root / 'live-memory.sqlite3')
        self.addCleanup(saved.close)
        self.assertEqual([row[0] for row in saved.execute('SELECT kind FROM session_notes ORDER BY position')],
                         ['said', 'viewer'])

    def test_a_model_error_or_bad_answer_keeps_the_raw_lines(self):
        for failure in (dict(side_effect=ConnectionError('ollama down')),
                        dict(return_value=iter([{'message': {'content': '{"notes": [ khong phai json'}}]))):
            for note in self.live.director.notes.items:
                note['merge_failed'] = False
            self.client = Mock()
            self.client.chat.configure_mock(**failure)
            job = self.live.notes_job()
            self.assertEqual(main.merge_session_notes(self.client, self.live, job), 'failed')
            self.assertEqual(len(self.raw()), 5)
            self.assertTrue(all(n['merge_failed'] for n in self.raw()))
            self.assertIsNone(self.live.notes_job())

    def test_no_model_call_while_a_comment_is_waiting(self):
        self.live.receive('u9', 'Bảo', 'Miu ơi', 'm-wait', platform_id='9')
        self.assertTrue(self.live.pending)
        self.assertIsNone(self.live.notes_job())
        ahead = main.LiveReplyAhead()
        self.addCleanup(ahead.close)
        self.assertIsNone(ahead.merge_notes(self.client, self.live))
        job = self.live.director.notes.merge_job()
        self.assertEqual(main.merge_session_notes(self.client, self.live, job), 'aborted')
        self.client.chat.assert_not_called()
        self.assertEqual(len(self.raw()), 5)
        self.assertFalse(any(n['merge_failed'] for n in self.raw()))

    def test_a_comment_arriving_mid_stream_stops_the_model(self):
        def arrive(index):
            if index:
                self.live.receive('u9', 'Bảo', 'Miu ơi', 'm-mid', platform_id='9')
        self.client.chat.return_value = self.stream(self.MERGED, on_chunk=arrive)
        job = self.live.notes_job()
        self.assertEqual(main.merge_session_notes(self.client, self.live, job), 'aborted')
        self.assertTrue(self.closed)  # the HTTP stream was closed, so Ollama stops generating
        self.assertEqual(len(self.raw()), 5)
        self.assertFalse(any(n['merge_failed'] for n in self.raw()))  # tried again later
        self.assertEqual(self.live.director.notes.stats['aborted'], 1)

    def test_no_merge_in_a_lively_room_or_with_few_lines(self):
        self.clock.now -= 39  # quiet for 1 s only
        self.live.director.stats.comment(self.clock.now)
        self.assertIsNone(self.live.notes_job())
        self.clock.now += 40
        self.assertIsNotNone(self.live.notes_job())
        self.live.director.notes.items = self.live.director.notes.items[:3]
        self.assertIsNone(self.live.notes_job())

    def test_the_merge_runs_on_its_own_worker_after_the_pocket_is_full(self):
        self.client.chat.return_value = self.stream(self.MERGED)
        ahead = main.LiveReplyAhead()
        self.addCleanup(ahead.close)
        future = ahead.merge_notes(self.client, self.live)
        self.assertEqual(future.result(timeout=5), 'merged')
        self.assertIsNone(ahead.merge_notes(self.client, self.live))  # nothing raw left


if __name__ == '__main__':
    unittest.main()
