"""M11: the Memory tab shows every session (one per Connect), deletes one, or resets everything."""
from datetime import datetime, timezone
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import patch

import memory_admin
import response_log
from conversation import Memory
from live_memory import MemoryJournal
from live_store import LiveStore
from tiktok_live import LiveComments

MIN = 60_000


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()


class TempDir(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


class StoreSessionTests(TempDir):
    def test_delete_one_session_keeps_the_others_and_opt_outs(self):
        store = LiveStore(self.folder / 'live-director.sqlite3', secret='')
        self.addCleanup(store.close)
        first, second = store.start_session('r1'), store.start_session('r2')
        for session, message in ((first, 'a'), (second, 'b'), (second, 'c')):
            store.record(store.event(session, 'comment', message_id=message, text='hi'))
        with store._db:
            store._db.execute("INSERT INTO viewers VALUES('v1', 0, 0, 1, 0, 0)")
            store._db.execute("INSERT INTO viewer_sessions VALUES('v1', ?)", (second,))
            store._db.execute("INSERT INTO memories VALUES('v1', 'mèo', (SELECT event_id FROM events WHERE session_id = ? LIMIT 1), 9e15)", (second,))
            store._db.execute("INSERT INTO opt_out VALUES('v9')")
        store.set_memory_session(second, 'live-5')
        rows = {row['session_id']: row for row in store.sessions()}
        self.assertEqual(rows[second]['events'], {'comment': 2})
        self.assertEqual(rows[second]['memory_session'], 'live-5')
        self.assertEqual(rows[second]['viewers'], 1)
        self.assertEqual(store.delete_session(second), 2)
        self.assertEqual([row['session_id'] for row in store.sessions()], [first])
        count = lambda table: store._db.execute(f'SELECT COUNT(*) FROM {table}').fetchone()[0]
        self.assertEqual((count('events'), count('viewers'), count('memories'), count('opt_out')), (1, 0, 0, 1))
        self.assertIsNone(store.delete_session('missing'))
        store.wipe(keep=[first])
        self.assertEqual((count('events'), count('sessions'), count('opt_out')), (0, 1, 1))


class JournalRangeTests(TempDir):
    def test_between_forget_and_wipe(self):
        journal = MemoryJournal(self.folder / 'live-memory.sqlite3', wall=lambda: 10_000)
        self.addCleanup(journal.close)
        with journal.db:
            for at, text in ((1000, 'một'), (5000, 'hai')):
                journal.db.execute("INSERT INTO spoken_ledger(channel, at_ms, kind, text, meta_json) VALUES('c', ?, 'comment', ?, '{}')", (at, text))
            journal.db.execute("INSERT INTO session_notes VALUES('c', 0, 5000, 'said', 'ghi chú', 1)")
        lines, notes = journal.between(4000, 6000)
        self.assertEqual([l['text'] for l in lines], ['hai'])
        self.assertEqual([n['text'] for n in notes], ['ghi chú'])
        self.assertEqual(journal.counts(), ([1000, 5000], [5000]))
        self.assertEqual(journal.forget_between(4000, 6000), 2)
        self.assertEqual(journal.counts(), ([1000], []))
        journal.wipe()
        self.assertEqual(journal.counts(), ([], []))


class ResponseLogRangeTests(TempDir):
    def test_remove_only_live_turns_in_range(self):
        path = self.folder / 'responses.jsonl'
        rows = [dict(kind='tiktok-live', started_at=iso(1000), input='a'), dict(kind='user', started_at=iso(2000), input='b'),
                dict(kind='tiktok-live', started_at=iso(2000), input='c'), dict(kind='tiktok-live', started_at=iso(9000), input='d')]
        path.write_text(''.join(json.dumps(row) + '\n' for row in rows) + 'not json\n', encoding='utf-8')
        self.assertEqual([row['input'] for _, row in response_log.live_turns(path)], ['a', 'c', 'd'])
        self.assertEqual(response_log.remove_between(1500, 5000, path), 1)
        kept = path.read_text(encoding='utf-8').splitlines()
        self.assertEqual(len(kept), 4)
        self.assertNotIn('"c"', ''.join(kept))


class DirectorForgetTests(TempDir):
    def test_forget_between_keeps_other_times(self):
        live = LiveComments(self.folder / 'live.json', clock=lambda: 1000.0, upgraded=True)
        self.addCleanup(live.close)
        director = live.director
        for at, text in ((100.0, 'Miu thích mèo lắm nha'), (200.0, 'Hôm nay trời mưa to ghê')):
            pair_id = director.memory.add(kind='comment', questions=['q'], answer=text, at=at)
            director.guard.record('comment', text, at=at)
            director.notes.add_pair(next(p for p in director.memory.pairs if p['id'] == pair_id))
        director.open_question = dict(at=200.0, text='Bạn thích gì?')
        self.assertEqual(director.forget_between(150.0, 250.0), 3)
        self.assertEqual([p['answer'] for p in director.memory.pairs], ['Miu thích mèo lắm nha'])
        self.assertEqual([e['text'] for e in director.guard.ledger.entries], ['Miu thích mèo lắm nha'])
        self.assertEqual(len(director.notes.items), 1)
        self.assertIsNone(director.open_question)


class LiveSessionsTests(TempDir):
    def setUp(self):
        super().setUp()
        self.log = self.folder / 'responses.jsonl'
        patcher = patch('response_log.LOG_PATH', self.log)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.live = LiveComments(self.folder / 'live.json', clock=time.monotonic, upgraded=True)
        self.addCleanup(self.live.close)
        live, now = self.live, int(time.time() * 1000)
        self.now = now
        live._open_store()
        store = live.store
        self.old, self.new = store.start_session('room-1'), store.start_session('room-2')
        with store._db:
            store._db.execute('UPDATE sessions SET started_at_ms = ?, ended_at_ms = ? WHERE session_id = ?',
                              (now - 180 * MIN, now - 150 * MIN, self.old))
            store._db.execute('UPDATE sessions SET started_at_ms = ?, ended_at_ms = ? WHERE session_id = ?',
                              (now - 20 * MIN, now - 10 * MIN, self.new))
        store.record(store.event(self.old, 'comment', message_id='x', text='hi'))
        store.set_memory_session(self.new, f'live-{now - 20 * MIN + 50}')
        long = live.memory_store()
        long.add('episode', 'summary', 'Buổi đầu kể chuyện mèo.', source_session=f'live-{now - 180 * MIN + 100}')
        long.add('self', 'fact', 'Miu thích mèo trắng.', source_session=f'live-{now - 20 * MIN + 50}')
        long.add('room', 'fact', 'Phòng hay hỏi về game.', pinned=True)
        live.memory_journal = MemoryJournal(self.folder / 'live-memory.sqlite3')
        with live.memory_journal.db:
            for at, text in ((now - 170 * MIN, 'Lời buổi cũ.'), (now - 15 * MIN, 'Lời buổi mới.')):
                live.memory_journal.db.execute("INSERT INTO spoken_ledger(channel, at_ms, kind, text, meta_json) "
                                               "VALUES('kenh', ?, 'comment', ?, '{}')", (at, text))
            live.memory_journal.db.execute("INSERT INTO session_notes VALUES('kenh', 0, ?, 'said', 'Đã bàn chuyện mèo.', 1)",
                                           (now - 14 * MIN,))
        rows = [dict(kind='tiktok-live', event_type='comment', started_at=iso(now - 12 * MIN), input='Miu ơi', output_spoken='Chào nha'),
                dict(kind='user', started_at=iso(now - 12 * MIN), input='chat riêng'),
                dict(kind='tiktok-live', event_type='comment', started_at=iso(now - 160 * MIN), input='cũ')]
        self.log.write_text(''.join(json.dumps(row, ensure_ascii=False) + '\n' for row in rows), encoding='utf-8')

    def test_list_detail_and_delete_one_session(self):
        live = self.live
        data = live.memory_sessions()
        new, old = data['sessions']
        self.assertEqual(new['id'], self.new)
        self.assertEqual((new['turns'], new['lines'], new['notes'], new['long']), (1, 1, 1, 1))
        self.assertEqual((old['turns'], old['lines'], old['long'], old['events']), (1, 1, 1, {'comment': 1}))  # long: from its time
        detail = live.memory_session_detail(self.new)
        self.assertEqual([i['text'] for i in detail['long']], ['Miu thích mèo trắng.'])
        self.assertEqual(detail['turns'][0]['output'], 'Chào nha')
        self.assertEqual([l['text'] for l in detail['lines']], ['Lời buổi mới.'])

        removed = live.delete_memory_session(self.new)
        self.assertEqual((removed['long'], removed['turns'], removed['short']), (1, 1, 2))
        self.assertEqual([s['id'] for s in live.memory_sessions()['sessions']], [self.old])
        self.assertEqual(sorted(i['text'] for i in live.memory_store().items.values()),
                         ['Buổi đầu kể chuyện mèo.', 'Phòng hay hỏi về game.'])
        self.assertEqual([json.loads(l)['input'] for l in self.log.read_text(encoding='utf-8').splitlines()], ['chat riêng', 'cũ'])
        with self.assertRaises(ValueError):
            live.memory_session_detail(self.new)

    def test_reset_everything_only_when_disconnected(self):
        live = self.live
        live.status = 'connected'
        with self.assertRaises(ValueError):
            live.reset_memory()
        live.status = 'disconnected'
        result = live.reset_memory()
        self.assertEqual(result['long'], 3)
        self.assertEqual(live.memory_sessions()['sessions'], [])
        self.assertEqual(live.memory_store().items, {})
        self.assertEqual(live.memory_journal.counts(), ([], []))
        self.assertEqual(self.log.read_text(encoding='utf-8'), '')

    def test_session_delete_waits_for_consolidation(self):
        self.live.consolidation = type('Running', (), {'done': lambda self: False})()
        with self.assertRaises(ValueError):
            self.live.delete_memory_session(self.new)


class ChatMemoryTests(TempDir):
    def test_view_delete_one_and_reset(self):
        path = self.folder / 'conversation.sqlite3'
        memory = Memory(path)
        memory.add('user', 'xin chào')
        memory.add('assistant', 'chào bạn')
        memory.remember('Bạn tên Quốc.')
        memory.remember('Bạn thích cà phê.')
        memory.db.close()
        data = memory_admin.chat_memory(path)
        self.assertEqual(data['history'], 2)
        self.assertEqual([m['text'] for m in data['memories']], ['Bạn thích cà phê.', 'Bạn tên Quốc.'])
        self.assertEqual(memory_admin.delete_chat_memory(path, data['memories'][0]['id']), 1)
        with self.assertRaises(ValueError):
            memory_admin.delete_chat_memory(path, data['memories'][0]['id'])
        self.assertEqual(memory_admin.reset_chat(path), dict(history=2, memories=1))
        self.assertEqual(memory_admin.chat_memory(path), dict(memories=[], history=0))
        self.assertEqual(memory_admin.chat_memory(self.folder / 'missing.sqlite3'), dict(memories=[], history=0))


if __name__ == '__main__':
    unittest.main()
