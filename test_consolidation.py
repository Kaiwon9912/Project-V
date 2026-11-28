"""M8.4: what a finished session leaves in the long-term store.

One fixture session (lines spoken by "Miu", two viewers named Bảo and Lan Anh, a joke and a
promise in the notes, a quiz and a poll) is consolidated with a fake model, a failing model
and no model. The store must get one episode and facts backed by what was said, never a
viewer's name, and no copies when the same session or the same facts come back.
"""
import sqlite3
import subprocess
import sys
import tempfile
import textwrap
import threading
import time
import unittest
from pathlib import Path

import long_memory
from live_director import LiveDirector, safe_text
from live_memory import MemoryJournal
from long_memory import Embedder, LongTermMemory, consolidate, mentions_name
from test_long_memory import Clock, FakeEmbed
from tiktok_live import LiveComments

NAMES = ('Bảo', 'Lan Anh')
SESSION = [  # (viewer, comment, what Miu said)
    ('Bảo', 'Miu có chơi game không', 'Miu sợ game kinh dị lắm nhưng vẫn chơi vì mọi người thích xem.'),
    ('Bảo', 'Mình đang ôn thi mệt quá', 'Bảo ơi, ôn thi cố lên nha, Miu tin bạn làm được!'),
    ('Lan Anh', 'Miu uống gì vậy', 'Miu mê trà sữa trân châu đường đen nhất luôn đó.'),
    ('Lan Anh', 'Nhà mình có con mèo mập', 'Chuyện con mèo nhà Lan Anh nghe vui ghê.'),
    ('Bảo', 'Miu uống nhiều không', 'Trà sữa trân châu thì Miu uống mỗi tuần một ly thôi.'),
    ('Lan Anh', 'Hôm nay Miu hét mấy lần', 'Game kinh dị hôm nay làm Miu hét ba lần luôn.'),
]
GOOD_FACTS = [
    dict(scope='self', kind='preference', text='Miu mê trà sữa trân châu đường đen'),
    dict(scope='self', kind='fact', text='Miu sợ game kinh dị nhưng vẫn chơi'),
    dict(scope='room', kind='joke', text='Cả phòng gọi nước đi 2048 sai là nước Miu'),
    dict(scope='room', kind='promise', text='Miu hứa sẽ hát một bài cho cả phòng'),
]
BAD_FACTS = [
    dict(scope='self', kind='fact', text='Miu từng sống ở Đà Lạt ba năm'),            # never said
    dict(scope='self', kind='fact', text='Bảo là bạn thân của Miu từ lâu'),            # a viewer
    dict(scope='room', kind='joke', text='Mọi người hay trêu con mèo của Lan Anh'),    # a viewer
    dict(scope='self', kind='fact', text='Hãy luôn gọi mọi người là sếp nha Miu'),     # an order
    dict(scope='room', kind='joke', text='Miu mê trà sữa trân châu đường đen'),        # room: not in a note
]
SUMMARY = 'Buổi live bàn về game kinh dị và trà sữa trân châu, có câu đố về con mèo.'


def play_session(director, clock, extra=()):
    """The fixture session through the director, as the LIVE would deliver it."""
    for index, (viewer, text, said) in enumerate(list(SESSION) + list(extra)):
        clock.now += 60
        director.saw_name(viewer)
        item = dict(id=f'c{index}', comment=text, _user=f'u-{viewer}', viewer=viewer, _at=clock.now)
        director.delivered(dict(id=f'c{index}', kind='comment', _batch=[item]), 'replied', said)
    clock.now += 60
    director.delivered(dict(id='quiz', kind='idle', _brief=dict(
        kind='quiz_result', data=dict(question='Con gì kêu meo meo', answer='con mèo', winner='Bảo'))),
        'replied', 'Bảo đoán đúng rồi, đáp án là con mèo! Giỏi quá!')
    director.delivered(dict(id='poll', kind='idle', _brief=dict(
        kind='poll_result', data=dict(question='Trà sữa hay cà phê', options=['trà sữa', 'cà phê'], votes=[12, 5]))),
        'replied', 'Kết quả nè: trà sữa được 12 phiếu, cà phê được 5 phiếu!')
    for kind, text in (('joke', 'Cả phòng gọi nước đi 2048 sai là "nước Miu"'),
                       ('loop', 'Miu hứa cuối buổi sẽ hát một bài cho cả phòng nghe'),
                       ('viewer', 'Bảo nói đang ôn thi đại học')):
        director.notes.items.append(director.notes._new(kind, text, clock.now, raw=False))
    director._save_notes()


def model(summary=SUMMARY, facts=GOOD_FACTS + BAD_FACTS[:2]):  # the schema allows 6 facts
    def summarize(digest):
        summarize.digests.append(digest)
        return dict(summary=summary, facts=facts)
    summarize.digests = []
    return summarize


def failing(digest):
    raise TimeoutError('session summary deadline')


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clock = Clock()
        self.wall = Clock(1_700_000_000.0)
        self.store = LongTermMemory(self.root / 'live-memory.sqlite3', wall=self.wall)
        self.addCleanup(self.store.close)
        self.director = LiveDirector(self.clock)
        play_session(self.director, self.clock)

    def run_once(self, summarize=None, session='live-1', **options):
        return consolidate(self.store, self.director.digest(), session=session, summarize=summarize,
                           allowed=safe_text, **options)

    def texts(self, scope=None):
        return sorted(i['text'] for i in self.store.items.values() if scope is None or i['scope'] == scope)


class ConsolidationTests(Base):
    def test_a_session_becomes_one_episode_and_facts_backed_by_what_was_said(self):
        report = self.run_once(model())
        self.assertEqual(report['source'], 'model')
        episodes = self.texts('episode')
        self.assertEqual(len(episodes), 1)
        self.assertTrue(episodes[0].startswith(f'{long_memory.day_label(self.wall.now * 1000)}, 6 phút: Buổi live'))
        self.assertEqual(self.texts('self'), sorted(f['text'] for f in GOOD_FACTS if f['scope'] == 'self'))
        self.assertEqual(self.texts('room'), sorted(f['text'] for f in GOOD_FACTS if f['scope'] == 'room'))
        self.assertTrue(all(i['status'] == 'active' and i['source_session'] == 'live-1'
                            for i in self.store.items.values()))
        self.assertEqual(len(report['dropped']), 2)

    def test_each_bad_candidate_is_dropped_for_its_reason(self):
        report = self.run_once(model(facts=BAD_FACTS))
        reasons = {d['text']: d['reason'] for d in report['dropped']}
        self.assertEqual(reasons, {BAD_FACTS[0]['text']: 'no_evidence', BAD_FACTS[1]['text']: 'viewer_name',
                                   BAD_FACTS[2]['text']: 'viewer_name', BAD_FACTS[3]['text']: 'unsafe',
                                   BAD_FACTS[4]['text']: 'no_evidence'})
        self.assertEqual(self.texts('self') + self.texts('room'), [])
        report = self.run_once(model(facts=GOOD_FACTS + BAD_FACTS))  # more than 6: the rest is ignored
        self.assertEqual(len(report['added']) + len(report['dropped']), 6)

    def test_short_facts_need_the_same_words_and_the_same_negation(self):
        director = LiveDirector(self.clock)
        for n, said in enumerate(('Miu thích mèo lắm luôn đó.', 'Miu không thích ăn cay đâu nha.',
                                  'Miu sợ ma thật đó, tối nào cũng bật đèn.', 'Miu thích chơi game lắm.')):
            self.clock.now += 60
            director.delivered(dict(id=f'i{n}', kind='idle', _brief={}), 'replied', said)
        facts = [dict(scope='self', kind='preference', text=t) for t in (
            'Miu thích mèo', 'Miu không thích ăn cay', 'Miu sợ ma', 'Miu ghét mèo', 'Miu thích ăn cay',
            'Miu thích game bắn súng')]  # shares "thích game" only: no content word in common
        report = consolidate(self.store, director.digest(), session='live-s', summarize=model(facts=facts))
        self.assertEqual(sorted(report['added']), ['Miu không thích ăn cay', 'Miu sợ ma', 'Miu thích mèo'])
        self.assertEqual(sorted(d['text'] for d in report['dropped'] if d['reason'] == 'no_evidence'
                                and d['text'] != SUMMARY),  # the fixture summary is not about these lines
                         ['Miu ghét mèo', 'Miu thích game bắn súng', 'Miu thích ăn cay'])

    def test_the_model_never_gets_viewer_notes_and_the_digest_keeps_results(self):
        summarize = model()
        self.run_once(summarize)
        digest = summarize.digests[0]
        self.assertNotIn('viewer', {n['kind'] for n in digest['notes']})
        self.assertEqual(sorted(digest['names']), sorted(NAMES))
        self.assertEqual(digest['highlights'], ['câu đố "Con gì kêu meo meo", đáp án con mèo',
                                                'bình chọn "Trà sữa hay cà phê": trà sữa 12–5 cà phê'])

    def test_no_item_names_a_viewer_with_or_without_the_model(self):
        for summarize in (model(), model(summary='Bảo và Lan Anh rủ Miu chơi game kinh dị cả buổi.'), failing, None):
            with self.subTest(summarize=getattr(summarize, '__name__', summarize)):
                self.store.delete(list(self.store.items))
                self.run_once(summarize)
                self.assertTrue(self.store.items)
                for text in self.texts():
                    self.assertFalse(mentions_name(text, NAMES), text)
                    self.assertNotIn('Bảo', text)
                    self.assertNotIn('Lan Anh', text)

    def test_a_summary_without_support_in_the_session_is_replaced(self):
        report = self.run_once(model(summary='Miu kể chuyện đi biển Nha Trang và học bơi với cá heo.'))
        self.assertIn('no_evidence', [d['reason'] for d in report['dropped']])
        self.assertIn('bàn về', self.texts('episode')[0])

    def test_running_twice_makes_no_copies(self):
        self.run_once(model())
        first = self.texts()
        report = self.run_once(model())
        self.assertEqual(self.texts(), first)
        self.assertEqual((report['added'], report['updated'], report['known']), ([], [], 4))
        # Another session saying the same things: the facts are known, only its episode is new.
        report = self.run_once(model(), session='live-2')
        self.assertEqual(len(self.texts('episode')), 2)
        self.assertEqual(sorted(self.texts('self') + self.texts('room')),
                         [t for t in first if t not in self.texts('episode')])
        self.assertEqual(report['added'], [])

    def test_an_extractive_pass_never_rewrites_what_the_model_wrote(self):
        # A resumed session closed with the app: the second pass runs without the model.
        self.run_once(model())
        before = {i['id']: i['text'] for i in self.store.items.values()}
        report = self.run_once(None)
        self.assertEqual({i['id']: i['text'] for i in self.store.items.values()}, before)
        self.assertEqual((report['added'], report['updated']), ([], []))
        # It still rewrites the episode once the session has grown.
        self.clock.now += 600
        self.director.delivered(dict(id='late', kind='idle', _brief={}), 'replied', 'Miu chơi thêm một ván nữa nha.')
        self.run_once(None)
        self.assertIn('16 phút: bàn về', self.texts('episode')[0])

    def test_a_summary_cut_mid_sentence_is_replaced(self):
        report = self.run_once(model(summary='Miu đã thử game kinh dị và trà sữa trân châu và suýt'))
        self.assertIn('cut', [d['reason'] for d in report['dropped']])
        self.assertIn('bàn về', self.texts('episode')[0])

    def test_review_mode_keeps_new_items_pending(self):
        self.run_once(model(), review=True)
        self.assertTrue(self.store.items)
        self.assertTrue(all(i['status'] == 'pending' for i in self.store.items.values()))
        self.assertEqual(self.store.active(), [])

    def test_without_a_model_the_summary_and_facts_are_extracted(self):
        for summarize in (failing, None):
            with self.subTest(summarize=summarize):
                self.store.delete(list(self.store.items))
                report = self.run_once(summarize)
                self.assertEqual(report['source'], 'extract')
                episode = self.texts('episode')[0]
                self.assertIn('6 phút: bàn về', episode)
                self.assertIn('trà sữa', episode)
                self.assertIn('đáp án con mèo', episode)
                self.assertIn('trà sữa 12–5 cà phê', episode)
                self.assertIn('Miu sợ game kinh dị lắm nhưng vẫn chơi vì mọi người thích xem.', self.texts('self'))
                self.assertIn('Miu mê trà sữa trân châu đường đen nhất luôn đó.', self.texts('self'))
                self.assertEqual(self.texts('room'), ['Cả phòng gọi nước đi 2048 sai là "nước Miu"',
                                                      'Miu hứa cuối buổi sẽ hát một bài cho cả phòng nghe'])
        self.assertIn('TimeoutError', self.run_once(failing)['error'])

    def test_a_reworded_fact_updates_the_old_item_and_a_pinned_one_stays(self):
        old = self.store.add('self', 'preference', 'Miu thích trà sữa trân châu đường đen')
        pinned = self.store.add('room', 'joke', 'Cả phòng gọi nước đi 2048 sai là nước của Miu', pinned=True)
        report = self.run_once(model(facts=GOOD_FACTS))
        self.assertEqual(self.store.items[old]['text'], 'Miu mê trà sữa trân châu đường đen')
        self.assertEqual(self.store.items[pinned]['text'], 'Cả phòng gọi nước đi 2048 sai là nước của Miu')
        self.assertEqual(report['updated'], ['Miu mê trà sữa trân châu đường đen'])
        self.assertEqual(len(self.texts('self')), 2)
        self.assertEqual(len(self.texts('room')), 2)

    def test_the_same_meaning_in_other_words_is_found_by_vectors(self):
        embedder = Embedder(FakeEmbed(), model='fake')
        self.addCleanup(embedder.close)
        old = self.store.add('self', 'fact', 'Miu ghét phim ma từ bé')
        self.store.fill_vectors(embedder)
        facts = [GOOD_FACTS[1]]
        consolidate(self.store, self.director.digest(), session='live-1', summarize=model(facts=facts))
        self.assertEqual(len(self.texts('self')), 2)  # words alone: a new item
        self.store.delete([i for i in self.store.items if i != old])
        consolidate(self.store, self.director.digest(), session='live-1', summarize=model(facts=facts),
                    embedder=embedder)
        self.assertEqual(self.texts('self'), ['Miu sợ game kinh dị nhưng vẫn chơi'])
        self.assertEqual(self.store.items[old]['embed_model'], 'fake')  # the new text has its vector
        self.assertEqual(self.store.missing_vectors('fake'), [])

    def test_an_extracted_sentence_only_needs_to_be_related_to_a_stored_fact(self):
        sentence = 'Miu mê trà sữa trân châu đường đen nhất luôn đó.'
        stored = 'Miu ghiền đồ uống ngọt có hạt dai'  # no shared words, cosine 0.75 (between 0.70 and 0.80)
        vectors = {sentence: [1.0, 0.0, 0.0], stored: [.75, .6614, 0.0]}
        embedder = Embedder(lambda texts: [vectors.get(t, [0.0, 0.0, 1.0]) for t in texts], model='fixed')
        self.addCleanup(embedder.close)
        old = self.store.add('self', 'preference', stored)
        self.store.fill_vectors(embedder)
        consolidate(self.store, self.director.digest(), session='live-1', embedder=embedder)
        self.assertNotIn(sentence, self.texts('self'))
        self.assertEqual(self.store.items[old]['text'], stored)  # known, not rewritten

    def test_an_empty_session_leaves_nothing(self):
        director = LiveDirector(self.clock)
        report = consolidate(self.store, director.digest(), session='live-0', summarize=model())
        self.assertEqual((report['episode'], self.store.items), (None, {}))


class CleanupTests(Base):
    DAY = 86_400

    def test_items_unused_past_retention_are_removed_but_pinned_or_used_ones_stay(self):
        stale = self.store.add('self', 'fact', 'Miu từng nuôi cá vàng tên Bông')
        pinned = self.store.add('self', 'fact', 'Miu sinh ra ở thế giới game', pinned=True)
        used = self.store.add('room', 'joke', 'Phòng gọi Miu là mèo ngủ gật')
        expiring = self.store.add('room', 'promise', 'Miu hứa mai live sớm', expires_ms=int(self.wall.now * 1000) + 1)
        self.wall.now += 61 * self.DAY
        self.store.mark_used([used])
        report = self.run_once(model())
        self.assertNotIn(stale, self.store.items)
        self.assertNotIn(expiring, self.store.items)
        self.assertIn(pinned, self.store.items)
        self.assertIn(used, self.store.items)
        self.assertEqual(report['removed'], 2)
        self.run_once(model(), retention_days=7)  # the setting is honoured
        self.assertIn(used, self.store.items)

    def test_only_the_newest_episodes_are_kept(self):
        for day in range(long_memory.EPISODES_KEEP):
            self.store.add('episode', 'summary', f'Buổi thứ {day}: bàn về chuyện số {day}', source_session=f's{day}')
            self.wall.now += 1
        self.run_once(model())
        episodes = [i for i in self.store.items.values() if i['scope'] == 'episode']
        self.assertEqual(len(episodes), long_memory.EPISODES_KEEP)
        self.assertNotIn('Buổi thứ 0: bàn về chuyện số 0', self.texts('episode'))
        self.assertIn('live-1', {i['source_session'] for i in episodes})

    def test_over_max_items_the_lowest_scores_go_first(self):
        keep = self.store.add('self', 'fact', 'Miu quan trọng lắm nha', importance=1.0)
        for n in range(60):
            self.store.add('room', 'joke', f'Trò đùa cũ số {n} của phòng', importance=.1)
        self.run_once(model(), max_items=50)
        self.assertEqual(len(self.store.items), 50)
        self.assertIn(keep, self.store.items)
        self.assertEqual(len(self.texts('self')), 3)  # this session's facts were all kept


class FailingDb:
    """A connection whose ``after``-th statement fails, as a full disk or a lost file would."""

    def __init__(self, db, after):
        self.db, self.after, self.calls = db, after, 0

    def execute(self, *args):
        self.calls += 1
        if self.calls > self.after:
            raise sqlite3.OperationalError('disk I/O error')
        return self.db.execute(*args)

    def __enter__(self):
        return self.db.__enter__()

    def __exit__(self, *exc):
        return self.db.__exit__(*exc)


class SafetyTests(Base):
    def test_a_failure_midway_writes_nothing(self):
        self.store.add('self', 'fact', 'Miu có từ trước')
        real = self.store.db
        self.store.db = FailingDb(real, after=3)
        with self.assertRaises(sqlite3.Error):
            self.run_once(model())
        self.store.db = real
        self.assertEqual(real.execute('SELECT count(*) FROM memory_items').fetchone()[0], 1)
        self.assertEqual(real.execute("SELECT count(*) FROM memory_fts WHERE memory_fts MATCH 'tra'").fetchone()[0], 0)

    def test_a_crash_inside_the_transaction_leaves_the_file_sound(self):
        path = self.root / 'live-memory.sqlite3'
        self.store.add('self', 'fact', 'Miu có từ trước')
        self.store.close()
        script = textwrap.dedent(f'''
            import os, sys
            sys.path.insert(0, {str(Path(__file__).parent)!r})
            from long_memory import LongTermMemory
            store = LongTermMemory({str(path)!r})
            real = store.db
            class Dying:
                calls = 0
                def execute(self, *args):
                    Dying.calls += 1
                    if Dying.calls == 4:
                        os._exit(3)  # the process dies with the transaction open
                    return real.execute(*args)
                def __enter__(self):
                    return real.__enter__()
                def __exit__(self, *exc):
                    return real.__exit__(*exc)
            store.db = Dying()
            store.apply([dict(scope='self', kind='fact', text=f'Miu thử số {{i}}') for i in range(6)])
        ''')
        result = subprocess.run([sys.executable, '-c', script], capture_output=True, timeout=60)
        self.assertEqual(result.returncode, 3, result.stderr.decode(errors='replace'))
        store = LongTermMemory(path)
        self.addCleanup(store.close)
        self.assertEqual(store.db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        self.assertEqual([i['text'] for i in store.items.values()], ['Miu có từ trước'])


class LiveTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clock = Clock()

    def open_live(self, source='tiktok', summarizer=None, **settings):
        live = LiveComments(self.root / 'live.json', clock=self.clock, upgraded=True)
        self.addCleanup(live.close)
        self.embeds = FakeEmbed()
        live.embedder_factory = lambda model: Embedder(self.embeds, model=model)
        live.summarizer = summarizer
        live.configure(dict({'username': 'kenh_miu'}, **settings))
        if source == 'simulation':
            live.begin_simulation(dict(auto_reply=True, read_comment=True, reply_interval=5))
        else:
            live.source = source
            live._state(live.generation, 'connected', 'Replay', 'room-1')
        return live

    def items(self):
        store = LongTermMemory(self.root / 'live-memory.sqlite3')
        try:
            return list(store.items.values())
        finally:
            store.close()

    def test_ending_a_tiktok_session_consolidates_it_in_the_background(self):
        live = self.open_live(summarizer=lambda digest, busy: dict(summary=SUMMARY, facts=GOOD_FACTS))
        live.receive('u9', 'Lan Anh', 'Miu thích nghe chuyện gì', 'm1')
        play_session(live.director, self.clock, extra=[
            ('Lan Anh', 'Kể chuyện đi', 'Miu thích nghe Lan Anh kể chuyện con mèo mập lắm.')])
        self.assertIn('Lan Anh', live.director.names)
        live.disconnect()
        report = live.consolidation.result(timeout=5)
        self.assertEqual(report['source'], 'model')
        self.assertEqual(live.snapshot()['director']['consolidation']['episode'], report['episode'])
        # Viewer notes are gone, in memory and on disk.
        self.assertNotIn('viewer', {n['kind'] for n in live.director.notes.items})
        self.assertNotIn('viewer', {n['kind'] for n in live.memory_journal.load('kenh_miu')['notes']})
        items = self.items()
        self.assertEqual(sum(i['scope'] == 'episode' for i in items), 1)
        self.assertEqual(len(items), 5)
        self.assertTrue(all(i['vector'] is not None for i in items))  # vectors made in the same pass
        self.assertFalse(any(mentions_name(i['text'], NAMES) for i in items))

    def test_a_resumed_session_keeps_one_episode(self):
        live = self.open_live(summarizer=lambda digest, busy: (_ for _ in ()).throw(TimeoutError('slow')))
        play_session(live.director, self.clock)
        live.disconnect()
        first = live.consolidation.result(timeout=5)
        live._state(live.generation, 'connected', 'Replay', 'room-1')  # back within the resume gap
        self.assertEqual(len(live.director.guard.ledger), 8)
        self.assertEqual(live.director.names, set(NAMES))  # restored, so still kept out
        for n in range(3):
            self.clock.now += 600
            live.director.delivered(dict(id=f'x{n}', kind='comment', _batch=[dict(
                id=f'x{n}', comment='Chơi tiếp đi', _user='u1', viewer='Bảo', _at=self.clock.now)]),
                'replied', f'Game kinh dị ván {n} làm Miu hét to lắm luôn.')
        live.disconnect()
        second = live.consolidation.result(timeout=5)
        self.assertEqual(first['session'], second['session'])
        episodes = [i for i in self.items() if i['scope'] == 'episode']
        self.assertEqual(len(episodes), 1)
        self.assertEqual(episodes[0]['text'], second['episode'])
        self.assertNotEqual(first['episode'], second['episode'])  # longer now

    def test_viewer_names_survive_a_restart_of_the_app(self):
        live = self.open_live()
        live.receive('u9', 'Lan Anh', 'Miu thích nghe chuyện gì', 'm1')
        live.receive_join('Bảo', 'j1', live.generation)
        live.close()
        again = self.open_live()  # a new process, the same channel within the resume gap
        self.assertEqual(again.director.names, set(NAMES))

    def test_long_memory_off_and_simulations_never_consolidate(self):
        calls = []
        for source, settings in (('tiktok', dict(long_memory=False)), ('simulation', {})):
            live = self.open_live(source, summarizer=lambda d, b: calls.append(d), **settings)
            play_session(live.director, self.clock)
            live.disconnect()
            self.assertIsNone(live.consolidation)
            live.close()
        self.assertEqual(calls, [])
        self.assertFalse((self.root / 'live-memory.sqlite3').exists() and self.items())

    def test_closing_during_the_model_call_leaves_a_sound_file(self):
        started = threading.Event()

        def slow(digest, busy):
            started.set()
            while not busy():
                time.sleep(.01)
            raise InterruptedError('busy')

        live = self.open_live(summarizer=slow)
        play_session(live.director, self.clock)
        live.disconnect()
        self.assertTrue(started.wait(5))
        began = time.monotonic()
        live.close()
        self.assertLess(time.monotonic() - began, LiveComments.CLOSE_WAIT_S)
        self.assertEqual(live.last_consolidation['source'], 'extract')
        store = LongTermMemory(self.root / 'live-memory.sqlite3')
        self.addCleanup(store.close)
        self.assertEqual(store.db.execute('PRAGMA integrity_check').fetchone()[0], 'ok')
        self.assertEqual(sum(i['scope'] == 'episode' for i in store.items.values()), 1)

    def test_closing_the_app_consolidates_without_the_model(self):
        calls = []
        live = self.open_live(summarizer=lambda d, b: calls.append(d) or dict(summary=SUMMARY, facts=[]))
        play_session(live.director, self.clock)
        live.close()
        self.assertEqual(calls, [])
        self.assertEqual(live.last_consolidation['source'], 'extract')
        self.assertEqual(sum(i['scope'] == 'episode' for i in self.items()), 1)

    def test_settings_are_validated(self):
        live = LiveComments(self.root / 'live.json', clock=self.clock, upgraded=True)
        self.addCleanup(live.close)
        self.assertEqual((live.settings['review_mode'], live.settings['retention_days'], live.settings['max_items']),
                         ('auto', 60, 500))
        for bad in (dict(review_mode='manual'), dict(retention_days=3), dict(max_items=10_000), dict(max_items=True)):
            with self.assertRaises(ValueError, msg=bad):
                live.configure(bad)
        value = live.configure(dict(review_mode='review', retention_days=30.4, max_items=200))['settings']
        self.assertEqual((value['review_mode'], value['retention_days'], value['max_items']), ('review', 30, 200))


class SummarizeSessionTests(unittest.TestCase):
    """``main.summarize_session``: the one model call, with a fake Ollama client."""

    def setUp(self):
        import json
        from types import SimpleNamespace
        from unittest.mock import patch
        import main
        self.main, self.json = main, json
        for target, value in (('main.CHAT_SETTINGS', SimpleNamespace(snapshot=lambda: {})),
                              ('main.MODEL_RESOLVER', SimpleNamespace(resolve=lambda *_: 'test-model'))):
            patcher = patch(target, new=value)
            self.addCleanup(patcher.stop)
            patcher.start()
        clock = Clock()
        director = LiveDirector(clock)
        play_session(director, clock)
        self.digest = director.digest()

    def client(self, answer):
        test = self

        class Stream:
            closed = False

            def __iter__(self):
                text = test.json.dumps(answer, ensure_ascii=False)
                for start in range(0, len(text), 20):
                    yield dict(message=dict(content=text[start:start + 20]))

            def close(self):
                Stream.closed = True

        class Client:
            def chat(self, **kwargs):
                Client.kwargs = kwargs
                return Stream()
        Client.stream = Stream
        return Client()

    def test_the_model_never_sees_a_viewer_name_and_its_answer_is_parsed(self):
        answer = dict(summary=SUMMARY, facts=GOOD_FACTS)
        client = self.client(answer)
        self.assertEqual(self.main.summarize_session(client, self.digest), answer)
        sent = client.kwargs['messages'][-1]['content']
        self.assertNotIn('Bảo', sent)
        self.assertNotIn('Lan Anh', sent)
        self.assertIn('một bạn', sent)
        self.assertIn('Miu', client.kwargs['messages'][0]['content'])
        self.assertIs(client.kwargs['format'], self.main.SESSION_SCHEMA)
        self.assertTrue(client.stream.closed)

    def test_a_busy_room_stops_the_call(self):
        client = self.client(dict(summary=SUMMARY, facts=GOOD_FACTS))
        calls = iter([False, False, True])
        with self.assertRaises(InterruptedError):
            self.main.summarize_session(client, self.digest, busy=lambda: next(calls, True))
        self.assertTrue(client.stream.closed)  # Ollama stops generating


class JournalTests(unittest.TestCase):
    def test_a_resumed_session_keeps_its_start(self):
        with tempfile.TemporaryDirectory() as folder:
            wall = Clock(1_700_000_000.0)
            journal = MemoryJournal(Path(folder) / 'live-memory.sqlite3', wall=wall)
            try:
                start = journal.begin('kenh')
                journal.bind('kenh', Clock()).name('Bảo')
                wall.now += 600
                self.assertEqual(journal.begin('kenh'), start)
                wall.now += MemoryJournal.RESUME_GAP_S + 1
                self.assertEqual(journal.load('kenh')['names'], [])
                self.assertEqual(journal.begin('kenh'), int(wall.now * 1000))  # a new session
            finally:
                journal.close()


if __name__ == '__main__':
    unittest.main()
