"""M8.3: the long-term store, the embedder with its deadline, and hybrid recall.

The embedder here is fake: fixed vectors built from a few concepts, so "the same meaning in
other words" is decided by the test, not by a model. Every check also runs without it.
"""
import copy
import sqlite3
import statistics
import tempfile
import threading
import time
import unittest
import zlib
from pathlib import Path

import numpy as np

import long_memory
from live_director import LiveDirector
from long_memory import Embedder, LongTermMemory
from tiktok_live import LiveComments

CONCEPTS = dict(fear=('sợ', 'ghê', 'kinh dị', 'ma '), tea=('trà sữa', 'trân châu'), meal=('ăn', 'bữa'),
                color=('màu', 'tím'), pet=('mèo', 'thú cưng'))


class FakeEmbed:
    """embed(texts): one unit per concept the text mentions, plus a small part unique to the text."""

    def __init__(self, delay=0.0, fail=False, fixed=None):
        self.delay, self.fail, self.fixed = delay, fail, dict(fixed or {})
        self.calls = 0

    def vector(self, text):
        if text in self.fixed:
            return list(self.fixed[text])
        low = f'{text.lower()} '
        v = np.zeros(32, np.float32)
        for index, words in enumerate(CONCEPTS.values()):
            if any(w in low for w in words):
                v[index] = 1.0
        v[8 + zlib.crc32(text.encode()) % 24] = .35
        return v.tolist()

    def __call__(self, texts):
        self.calls += 1
        if self.delay:
            time.sleep(self.delay)
        if self.fail:
            raise ConnectionError('ollama is not running')
        return [self.vector(t) for t in texts]


class Clock:
    def __init__(self, now=1000.0):
        self.now = now

    def __call__(self):
        return self.now


def comment(index, text, user='u1', viewer='Bảo', at=0.0):
    item = dict(id=f'c{index}', comment=text, _user=user, viewer=viewer, _at=at)
    return dict(id=f'c{index}', kind='comment', _batch=[item])


def idle(embedder):
    """Wait for every queued embedding (both workers)."""
    embedder.background(lambda: None).result()
    embedder.queries.submit(lambda: None).result()


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clock = Clock()
        self.wall = Clock(1_700_000_000.0)
        self.store = LongTermMemory(self.root / 'live-memory.sqlite3', wall=self.wall)
        self.addCleanup(self.store.close)

    def embedder(self, embed=None, deadline_ms=150):
        embedder = Embedder(embed or FakeEmbed(), model='fake', deadline_ms=deadline_ms)
        self.addCleanup(embedder.close)
        return embedder

    def director(self, embedder=None, long=True):
        director = LiveDirector(self.clock, memory_pairs=4)
        director.long = self.store.bind() if long else None
        if embedder is not None:
            director.set_embedder(embedder)
            if long:
                self.store.fill_vectors(embedder)
        return director

    def remembered(self, director, text, index=1):
        context = director.context(comment(index, text, at=self.clock.now)['_batch'])
        return [m['text'] for m in context.get('memory', [])]


class StoreTests(Base):
    def test_words_with_or_without_accents_find_an_item(self):
        self.store.add('self', 'preference', 'Miu mê trà sữa trân châu đường đen')
        self.store.add('self', 'fact', 'Miu sợ đom đóm')
        director = self.director()
        self.assertEqual(self.remembered(director, 'tra sua tran chau ngon khong'),
                         ['Miu mê trà sữa trân châu đường đen'])
        # Every content word has a đ: FTS5 alone keeps đ apart from d, the keywords column does not.
        self.assertEqual(self.remembered(director, 'dom dom o dau', 2), ['Miu sợ đom đóm'])
        self.assertEqual(self.remembered(director, 'Đom đóm ở đâu', 3), ['Miu sợ đom đóm'])
        self.assertEqual(self.remembered(director, 'hôm nay trời mưa', 4), [])

    def test_an_item_matched_only_by_meaning_needs_the_cosine_threshold(self):
        item = 'Miu kể về một chuyện cũ'
        base = np.zeros(32, np.float32)
        base[0] = 1.0
        near, far = np.zeros(32, np.float32), np.zeros(32, np.float32)
        near[0], near[1] = .75, (1 - .75 ** 2) ** .5   # cosine .75 ≥ .70
        far[0], far[1] = .60, .80                       # cosine .60 < .70
        embed = FakeEmbed(fixed={item: base, 'câu hỏi gần': near, 'câu hỏi xa': far})
        self.store.add('room', 'fact', item)
        director = self.director(self.embedder(embed))
        self.assertEqual(self.remembered(director, 'câu hỏi gần'), [item])
        self.assertEqual(self.remembered(director, 'câu hỏi xa', 2), [])

    def test_delete_removes_the_row_and_its_index(self):
        first = self.store.add('self', 'fact', 'Miu nuôi một con mèo ảo tên Bơ')
        self.store.delete([first])
        director = self.director()
        self.assertEqual(self.remembered(director, 'con mèo ảo tên Bơ'), [])
        db = sqlite3.connect(self.root / 'live-memory.sqlite3')
        self.addCleanup(db.close)
        self.assertEqual(db.execute('SELECT count(*) FROM memory_items').fetchone()[0], 0)
        self.assertEqual(db.execute("SELECT count(*) FROM memory_fts WHERE memory_fts MATCH 'meo'").fetchone()[0], 0)

    def test_no_column_can_name_a_viewer(self):
        columns = [row[1] for row in self.store.db.execute('PRAGMA table_info(memory_items)')]
        self.assertFalse([c for c in columns if any(w in c for w in ('user', 'viewer', 'actor', 'name'))])

    def test_vectors_are_filled_in_the_background_and_redone_for_a_new_model(self):
        for text in ('Miu sợ game kinh dị', 'Miu thích màu tím', 'Phòng gọi nước 2048 sai là nước Miu'):
            self.store.add('self', 'fact', text)
        embedder = self.embedder()
        self.assertEqual(len(self.store.missing_vectors('fake')), 3)
        self.assertEqual(self.store.fill_vectors(embedder), 3)
        self.assertEqual(self.store.snapshot('fake')['vectors'], 3)
        self.assertEqual(len(self.store.missing_vectors('other-model')), 3)
        self.assertEqual(self.store.vectors('other-model')[0], [])
        reopened = LongTermMemory(self.root / 'live-memory.sqlite3', wall=self.wall)
        self.addCleanup(reopened.close)
        self.assertEqual(len(reopened.vectors('fake')[0]), 3)  # vectors are kept on disk


class RecallTests(Base):
    def test_the_same_meaning_in_other_words_is_found_only_with_embedding(self):
        self.store.add('self', 'fact', 'Miu sợ game kinh dị nhưng vẫn chơi')
        question = 'Miu có thấy ghê mấy trò ma không'
        self.assertEqual(self.remembered(self.director(), question), [])
        with_meaning = self.director(self.embedder())
        context = with_meaning.context(comment(1, question, at=self.clock.now)['_batch'])
        self.assertEqual([(m['about'], m['text']) for m in context['memory']],
                         [('self', 'Miu sợ game kinh dị nhưng vẫn chơi')])

    def test_a_failing_or_late_embedder_gives_exactly_the_words_only_result(self):
        self.store.add('self', 'fact', 'Miu sợ game kinh dị nhưng vẫn chơi')
        self.store.add('self', 'preference', 'Miu mê trà sữa trân châu đường đen')
        self.store.add('room', 'joke', 'Phòng gọi nước 2048 sai là nước Miu')
        questions = ['Miu có thấy ghê mấy trò ma không', 'Trà sữa trân châu hôm nay sao rồi',
                     'nhớ vụ nước 2048 sai không']
        expected = [self.director().context(comment(i, q, at=self.clock.now)['_batch']) for i, q in enumerate(questions)]
        for embed in (FakeEmbed(fail=True), FakeEmbed(delay=.4)):
            director = self.director()
            embedder = self.embedder(embed, deadline_ms=50)
            director.set_embedder(embedder)
            started = time.perf_counter()
            got = [director.context(comment(i, q, at=self.clock.now)['_batch']) for i, q in enumerate(questions)]
            self.assertEqual(got, expected)
            self.assertLess(time.perf_counter() - started, 1.0)  # never waits past the deadline per text
            self.assertGreaterEqual(embedder.snapshot()['fallback'], 1)

    def test_the_prompt_stays_the_same_when_a_late_vector_arrives(self):
        self.store.add('self', 'fact', 'Miu sợ game kinh dị nhưng vẫn chơi')
        self.store.fill_vectors(self.embedder())  # the item has its vector; only the query is late
        director = self.director()
        embedder = self.embedder(FakeEmbed(delay=.2), deadline_ms=50)
        director.set_embedder(embedder)
        row = comment(1, 'Miu có thấy ghê mấy trò ma không', at=self.clock.now)
        first = director.context(row['_batch'])
        self.assertNotIn('memory', first)
        idle(embedder)
        self.assertIsNotNone(embedder.cached('Miu có thấy ghê mấy trò ma không'))
        self.assertEqual(director.context(row['_batch']), first)  # LiveReplyAhead can reuse its reply
        # A new comment later uses its vector as soon as it is ready.
        late = comment(2, 'Miu có thấy ghê mấy trò ma không nhỉ', at=self.clock.now)
        embedder.prefetch(late['_batch'][0]['comment'])
        idle(embedder)
        self.assertIn('memory', director.context(late['_batch']))

    def test_a_used_item_rests_three_lines_and_ten_minutes(self):
        self.store.add('self', 'preference', 'Miu mê trà sữa trân châu đường đen')
        director = self.director(self.embedder())
        row = comment(1, 'Trà sữa trân châu ngon không Miu', at=self.clock.now)
        self.assertTrue(director.context(row['_batch']).get('memory'))
        director.delivered(row, 'replied', 'Ngon lắm, Miu mê trân châu đường đen.')
        again = comment(2, 'Trà sữa trân châu ở đâu ngon', at=self.clock.now)
        self.clock.now += 601  # ten minutes pass at once: now only the three lines hold it back
        self.wall.now += 601
        for index in range(3):
            self.assertNotIn('memory', director.context(again['_batch']), f'line {index + 1} after use')
            director.delivered(comment(10 + index, f'chuyện số {index}', at=self.clock.now), 'replied',
                               f'Ừ chuyện số {index} vui ghê.')
        self.assertIn('memory', director.context(again['_batch']))

    def test_a_used_item_rests_ten_minutes_even_after_three_lines(self):
        self.store.add('self', 'preference', 'Miu mê trà sữa trân châu đường đen')
        director = self.director()
        row = comment(1, 'Trà sữa trân châu ngon không Miu', at=self.clock.now)
        director.delivered(row, 'replied', 'Ngon lắm, Miu mê trân châu đường đen.')
        for index in range(5):
            director.delivered(comment(10 + index, f'chuyện số {index}', at=self.clock.now), 'replied',
                               f'Ừ chuyện số {index} vui ghê.')
        again = comment(2, 'Trà sữa trân châu ở đâu ngon', at=self.clock.now)
        items = lambda: [m for m in director.context(again['_batch']).get('memory', []) if m['about'] == 'self']
        self.wall.now += 590  # (the old pair is now a session note, which may come back: not checked here)
        self.assertEqual(items(), [])
        self.wall.now += 11
        self.assertEqual(len(items()), 1)

    def test_use_count_is_written_only_once_the_line_was_heard(self):
        item = self.store.add('self', 'preference', 'Miu mê trà sữa trân châu đường đen')
        director = self.director()
        row = comment(1, 'Trà sữa trân châu ngon không Miu', at=self.clock.now)
        for _ in range(3):
            director.context(row['_batch'])
        copy.deepcopy(director).delivered(row, 'replied', 'Ngon lắm.')  # the preview projection
        count = lambda: self.store.db.execute('SELECT use_count FROM memory_items WHERE id = ?', (item,)).fetchone()[0]
        self.assertEqual(count(), 0)
        director.delivered(row, 'replied', 'Ngon lắm, Miu mê trân châu.')
        self.assertEqual(count(), 1)

    def test_recall_takes_under_5_ms_at_p95_with_500_items(self):
        rng = np.random.default_rng(7)
        topics = ['trà sữa', 'game kinh dị', 'mèo', 'màu tím', 'mưa', 'bóng đá', 'phim hoạt hình', 'nấu ăn']
        for index in range(500):
            self.store.add(('self', 'room', 'episode')[index % 3], 'fact',
                           f'Chuyện {index}: Miu kể về {topics[index % 8]} và {topics[(index * 3) % 8]} lần {index}')
        vectors = rng.standard_normal((500, 1024)).astype(np.float32)
        vectors /= np.linalg.norm(vectors, axis=1, keepdims=True)
        self.store.set_vectors('fake', zip(sorted(self.store.items), vectors))
        director = self.director()
        embedder = self.embedder()
        director.set_embedder(embedder)
        for index in range(60):
            director.notes.add_pair(dict(at=self.clock.now, viewers=['Bạn'], questions=[f'trà sữa số {index}'],
                                         answer=f'Trà sữa số {index} ngon.'))
        query = rng.standard_normal(1024).astype(np.float32)
        query /= np.linalg.norm(query)
        samples = []
        for _ in range(200):
            started = time.perf_counter()
            long_memory.recall('Miu ơi trà sữa với game kinh dị thì sao', query, director.notes, director.long,
                               embedder, now=self.clock.now, turn=0, now_ms=self.store._now_ms(), skip=['Miu'])
            samples.append((time.perf_counter() - started) * 1000)
        p95 = sorted(samples)[int(len(samples) * .95)]
        self.assertLess(p95, 5.0, f'p50 {statistics.median(samples):.2f} ms, p95 {p95:.2f} ms')


class GuardTests(Base):
    def test_a_question_reworded_with_other_words_is_cut_only_with_embedding(self):
        line = 'Hay ghê. Cả nhà đã dùng bữa tối chưa nè?'
        plain = LiveDirector(self.clock)
        plain.guard.record('comment', 'Chào cả nhà. Mọi người hôm nay ăn gì chưa?')
        self.assertFalse(plain.guard.polish(line)[1]['question_cut'])

        director = LiveDirector(self.clock)
        embedder = self.embedder()
        director.set_embedder(embedder)
        director.guard.record('comment', 'Chào cả nhà. Mọi người hôm nay ăn gì chưa?')
        idle(embedder)  # the asked question's vector is made in the background
        director.prepare_polish(line)
        text, flags = director.guard.polish(line)
        self.assertTrue(flags['question_cut'])
        self.assertEqual(text, 'Hay ghê.')
        # A different question about another thing is kept.
        other = 'Hay ghê. Mọi người thích màu tím không?'
        self.assertFalse(director.guard.polish(other)[1]['question_cut'])

    def test_an_unreachable_model_is_not_asked_again_for_a_while(self):
        embed = FakeEmbed(fail=True)
        embedder = self.embedder(embed, deadline_ms=100)
        self.assertIsNone(embedder.settle('câu một'))
        calls = embed.calls
        started = time.perf_counter()
        self.assertIsNone(embedder.settle('câu hai'))
        self.assertLess(time.perf_counter() - started, .05)
        self.assertEqual(embed.calls, calls)
        snapshot = embedder.snapshot()
        self.assertFalse(snapshot['ready'])
        self.assertIn('ConnectionError', snapshot['error'])


class LiveTests(Base):
    def open_live(self, source='tiktok', **settings):
        live = LiveComments(self.root / 'live.json', clock=self.clock, upgraded=True)
        self.addCleanup(live.close)
        self.embeds = FakeEmbed()
        live.embedder_factory = lambda model: Embedder(self.embeds, model=model)
        live.configure(dict({'username': 'kenh_miu'}, **settings))
        if source == 'simulation':
            live.begin_simulation(dict(auto_reply=True, read_comment=True, reply_interval=5))
        else:
            live.source = source
            live._state(live.generation, 'connected', 'Replay', 'room-1')
        return live

    def test_a_tiktok_session_gets_the_store_and_the_embedder(self):
        self.store.add('self', 'fact', 'Miu sợ game kinh dị nhưng vẫn chơi')
        live = self.open_live()
        self.assertIsNotNone(live.director.long)
        self.assertIs(live.director.embedder, live.embedder)
        self.assertIs(live.director.guard.embedder, live.embedder)
        idle(live.embedder)
        self.assertEqual(live.long_store.snapshot('bge-m3')['vectors'], 1)
        snapshot = live.snapshot()['director']
        self.assertEqual((snapshot['long_memory']['active'], snapshot['embedding']['model']), (1, 'bge-m3'))
        live.receive('u1', 'Bảo', 'Miu có thấy ghê mấy trò ma không', 'm1')
        idle(live.embedder)  # the comment's vector is made while it waits in the queue
        self.assertIsNotNone(live.embedder.cached('Miu có thấy ghê mấy trò ma không'))
        live.disconnect()
        self.assertIsNone(live.director.long)
        self.assertIsNone(live.director.embedder)

    def test_long_memory_off_leaves_the_m8_2_director(self):
        live = self.open_live(long_memory=False)
        self.assertIsNone(live.director.long)
        self.assertIsNone(live.director.embedder)
        self.assertEqual(self.embeds.calls, 0)
        live.configure({'long_memory': True})  # switched on while live
        self.assertIsNotNone(live.director.long)
        live.configure({'embedding': False})
        self.assertIsNone(live.director.embedder)
        self.assertIsNotNone(live.director.long)

    def test_a_simulation_never_reads_or_writes_the_store(self):
        item = self.store.add('self', 'preference', 'Miu mê trà sữa trân châu đường đen')
        live = self.open_live(source='simulation')
        self.assertIsNone(live.director.long)
        self.assertIsNone(live.director.embedder)
        row = comment(1, 'Trà sữa trân châu ngon không Miu', at=self.clock.now)
        self.assertNotIn('memory', live.director.context(row['_batch']))
        live.director.delivered(row, 'replied', 'Ngon lắm.')
        self.assertEqual(self.store.db.execute('SELECT use_count FROM memory_items WHERE id = ?',
                                               (item,)).fetchone()[0], 0)
        self.assertEqual(self.embeds.calls, 0)

    def test_settings_are_validated(self):
        live = LiveComments(self.root / 'live.json', clock=self.clock, upgraded=True)
        self.addCleanup(live.close)
        self.assertEqual(live.settings['embed_model'], 'bge-m3')
        for bad in (dict(embed_deadline_ms=10), dict(recall_per_turn=4), dict(embedding='yes'),
                    dict(embed_model='bge m3; rm'), dict(long_memory=1)):
            with self.assertRaises(ValueError, msg=bad):
                live.configure(bad)
        value = live.configure(dict(embed_deadline_ms=300.4, recall_per_turn=0, embed_model=' nomic-embed-text:v1.5 '))
        self.assertEqual((value['settings']['embed_deadline_ms'], value['settings']['recall_per_turn'],
                          value['settings']['embed_model']), (300, 0, 'nomic-embed-text:v1.5'))
        self.assertEqual(live.director.recall_per_turn, 0)


if __name__ == '__main__':
    unittest.main()
