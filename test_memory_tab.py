"""M8.5: the Memory tab's backend — settings, operator actions on the long-term store, the
HTTP API and real deletion. The browser part is in ``test_tiktok_live_browser.py``."""
import json
import tempfile
import unittest
import urllib.error
import urllib.request
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch

import response_log
from long_memory import Embedder, LongTermMemory
from test_long_memory import Clock, FakeEmbed
from tiktok_live import LiveComments

SECRET = 'Miu nuôi ngựa vằn tên Zebraquoc ở ban công'


def wait(live):
    """Wait for the background vector work of the live's embedder."""
    if live.embedder is not None:
        live.embedder.background(lambda: None).result(5)


class Base(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clock = Clock()
        self.embeds = FakeEmbed()
        self.live = self.open_live()

    def open_live(self, **settings):
        live = LiveComments(self.root / 'live.json', clock=self.clock, upgraded=True)
        self.addCleanup(live.close)
        live.embedder_factory = lambda model: Embedder(self.embeds, model=model)
        if settings:
            live.configure(settings)
        return live

    def op(self, action, **value):
        return self.live.operator(action, value)

    def texts(self, **filters):
        return [i['text'] for i in self.live.memory_list(**filters)['items']]


class SettingsTests(Base):
    def test_the_repeat_guard_limits_are_settings_applied_at_once(self):
        self.assertEqual({k: self.live.settings[k] for k in LiveComments.GUARD_SETTINGS},
                         dict(question_cooldown_min=20, phrase_limit=2, topic_limit=3, topic_rest_min=5))
        guard = self.live.director.guard
        self.assertEqual({k: guard.settings[k] for k in LiveComments.GUARD_SETTINGS},
                         {k: type(guard.DEFAULTS[k])(self.live.settings[k]) for k in LiveComments.GUARD_SETTINGS})
        self.live.configure(dict(question_cooldown_min=45, phrase_limit=3.2, topic_limit=4, topic_rest_min=12))
        self.assertEqual((guard.settings['question_cooldown_min'], guard.settings['phrase_limit'],
                          guard.settings['topic_limit'], guard.settings['topic_rest_min']), (45, 3, 4, 12))
        for bad in (dict(question_cooldown_min=4), dict(phrase_limit=6), dict(topic_limit=1), dict(topic_rest_min=31),
                    dict(topic_limit=True)):
            with self.assertRaises(ValueError, msg=bad):
                self.live.configure(bad)


class ActionTests(Base):
    def test_the_operator_adds_pinned_lore_with_a_vector(self):
        item = self.op('memory_add', scope='self', kind='preference', text='Miu mê trà sữa trân châu')
        wait(self.live)
        row = self.live.memory_list()['items'][0]
        self.assertEqual((row['id'], row['scope'], row['kind'], row['pinned'], row['status'], row['vector']),
                         (item, 'self', 'preference', True, 'active', True))
        for bad in (dict(scope='episode', text='x'), dict(scope='self', kind='summary', text='x'),
                    dict(scope='self', text=''), dict(scope='room', text='a' * 201)):
            with self.assertRaises(ValueError, msg=bad):
                self.op('memory_add', **bad)

    def test_editing_rewrites_the_text_and_its_vector(self):
        item = self.op('memory_add', scope='room', kind='joke', text='Cả phòng gọi Miu là mèo hét')
        wait(self.live)
        store = self.live.long_store
        before = store.items[item]['vector'].copy()
        self.op('memory_edit', id=item, text='Cả phòng gọi Miu là mèo sợ ma')
        self.assertEqual(store.items[item]['text'], 'Cả phòng gọi Miu là mèo sợ ma')
        wait(self.live)
        self.assertIsNotNone(store.items[item]['vector'])
        self.assertFalse((store.items[item]['vector'] == before).all())  # computed again for the new text
        self.assertEqual(self.texts(text='so ma'), ['Cả phòng gọi Miu là mèo sợ ma'])  # index follows the edit
        for bad in (dict(id=item, text=''), dict(id=item, text='x' * 201), dict(id=999, text='y'),
                    dict(id=item, text='y', kind='summary'), dict(id='1', text='y')):
            with self.assertRaises(ValueError, msg=bad):
                self.op('memory_edit', **bad)

    def test_pin_and_approve(self):
        store = self.live.memory_store()
        pending = store.add('self', 'fact', 'Miu từng thua 2048 ba ván liền', status='pending', pinned=False)
        self.op('memory_pin', id=pending, pinned=True)
        self.assertTrue(store.items[pending]['pinned'])
        self.op('memory_pin', id=pending, pinned=False)
        self.assertFalse(store.items[pending]['pinned'])
        self.assertEqual(self.live.memory_status()['pending'], 1)
        self.assertEqual(self.texts(status='pending'), ['Miu từng thua 2048 ba ván liền'])
        self.op('memory_approve', ids=[pending])
        self.assertEqual(store.items[pending]['status'], 'active')
        self.assertEqual(self.live.memory_status()['pending'], 0)

    def test_deleting_is_real(self):
        store = self.live.memory_store()
        keep = store.add('self', 'fact', 'Miu thích màu tím')
        secret = store.add('room', 'fact', SECRET)
        self.assertEqual(self.op('memory_delete', ids=[secret]), 1)
        self.assertEqual(self.texts(), ['Miu thích màu tím'])
        self.assertEqual(self.texts(text='zebraquoc'), [])
        files = [p for p in self.root.glob('live-memory.sqlite3*') if p.is_file()]
        for path in files:  # not in the rows, the FTS index, the freed pages or the WAL
            self.assertNotIn(b'zebraquoc', path.read_bytes().lower(), path.name)
        self.assertIn(keep, store.items)
        for bad in ([], [True], ['1'], [1.0]):  # True == 1 in Python: it must not delete item 1
            with self.assertRaises(ValueError, msg=bad):
                self.op('memory_delete', ids=bad)
        self.assertIn(keep, store.items)

    def test_clearing_a_scope_or_everything(self):
        store = self.live.memory_store()
        for scope, text in (('self', 'Miu sợ ma'), ('room', SECRET), ('episode', '18/11, 30 phút: bàn về trà sữa')):
            store.add(scope, 'summary' if scope == 'episode' else 'fact', text, pinned=True)
        self.assertEqual(self.op('memory_clear', scope='episode'), 1)
        self.assertEqual(sorted(i['scope'] for i in store.items.values()), ['room', 'self'])
        with self.assertRaises(ValueError):
            self.op('memory_clear', scope='all')  # two steps: the typed confirmation is required
        with self.assertRaises(ValueError):
            self.op('memory_clear', scope='viewer')
        self.assertEqual(self.op('memory_clear', scope='all', confirm='XÓA'), 2)
        self.assertEqual(store.items, {})
        for path in self.root.glob('live-memory.sqlite3*'):
            self.assertNotIn(b'zebraquoc', path.read_bytes().lower(), path.name)

    def test_the_list_filters_searches_and_pages(self):
        store = self.live.memory_store()
        store.add('self', 'fact', 'Miu sợ đom đóm')
        store.add('room', 'joke', 'Phòng gọi Miu là mèo hét', source_session='live-1')
        self.clock.now += 1
        for n in range(55):
            store.add('episode', 'summary', f'Buổi số {n}: bàn về trà sữa', source_session='live-2')
        self.assertEqual(len(self.texts()), LiveComments.MEMORY_PAGE)
        page = self.live.memory_list(offset=50)
        self.assertEqual((page['total'], len(page['items'])), (57, 7))
        self.assertEqual(self.texts(scope='self'), ['Miu sợ đom đóm'])
        self.assertEqual(self.texts(text='dom dom'), ['Miu sợ đom đóm'])  # no accents, đ as d
        self.assertEqual(self.texts(text='hé'), ['Phòng gọi Miu là mèo hét'])  # a word being typed
        latest = self.live.memory_list(latest=True)
        self.assertEqual((latest['total'], latest['latest_session']), (55, 'live-2'))
        self.assertTrue(all(i['new'] for i in latest['items']))
        for bad in (dict(scope='viewer'), dict(status='deleted'), dict(offset=-1), dict(offset='x')):
            with self.assertRaises(ValueError, msg=bad):
                self.live.memory_list(**bad)

    def test_status_and_export(self):
        store = self.live.memory_store()
        store.add('self', 'fact', 'Miu sợ ma')
        store.add('room', 'promise', 'Miu hứa hát', status='pending')
        status = self.live.memory_status()
        self.assertEqual((status['items'], status['active'], status['pending'], status['model'], status['in_use']),
                         (2, 1, 1, 'bge-m3', False))
        self.assertEqual(self.op('memory_reindex'), True)
        wait(self.live)
        self.assertEqual(self.live.memory_status()['vectors'], 1)
        export = self.live.memory_export()
        self.assertEqual([i['text'] for i in export['items']], ['Miu sợ ma', 'Miu hứa hát'])
        self.assertNotIn('embedding', json.dumps(export))

    def test_with_long_memory_off_the_store_can_be_reviewed_but_ollama_is_never_called(self):
        live = self.open_live(long_memory=False)
        self.live = live
        item = self.op('memory_add', scope='self', text='Miu thích mưa')
        self.op('memory_edit', id=item, text='Miu thích nghe tiếng mưa')
        self.assertEqual(self.op('memory_reindex'), False)
        self.assertIsNone(live.embedder)
        self.assertEqual(self.embeds.calls, 0)
        self.assertEqual(self.texts(), ['Miu thích nghe tiếng mưa'])

    def test_changing_the_embedding_model_reindexes_with_the_new_one(self):
        self.op('memory_add', scope='self', text='Miu sợ ma')
        wait(self.live)
        self.assertTrue(self.live.memory_list()['items'][0]['vector'])
        self.live.configure(dict(embed_model='nomic-embed-text'))
        self.assertEqual(self.live.memory_status()['vectors'], 0)  # vectors of the old model do not count
        self.assertFalse(self.live.memory_list()['items'][0]['vector'])  # shown as "chưa có vector"
        self.op('memory_reindex')
        wait(self.live)
        self.assertEqual((self.live.embedder.model, self.live.memory_status()['vectors']), ('nomic-embed-text', 1))
        self.assertTrue(self.live.memory_list()['items'][0]['vector'])

    def test_clearing_the_response_log(self):
        log = self.root / 'responses.jsonl'
        log.write_text('{"a": 1}\n' * 10, encoding='utf-8')
        with patch.object(response_log, 'LOG_PATH', log):
            self.assertEqual(self.op('clear_response_log'), 100)
        self.assertEqual(log.read_bytes(), b'')

    def test_the_guard_snapshot_counts_topics(self):
        director = self.live.director
        for n in range(3):
            director.delivered(dict(id=f'i{n}', kind='idle', _brief={}), 'replied', f'Trà sữa trân châu số {n} ngon ghê.')
        mentions = director.snapshot()['guard']['mentions']
        self.assertIn('trà sữa trân châu', [m['text'] for m in mentions][0])
        self.assertEqual(mentions[0]['count'], 3)


class HttpTests(Base):
    def setUp(self):
        super().setUp()
        from avatar_3d import AvatarServer
        self.server = AvatarServer(SimpleNamespace(live_comments=self.live, is_ready=True, emit=Mock()))
        self.addCleanup(self.server.close)
        self.base = f'http://127.0.0.1:{self.server.http.server_port}'

    def request(self, path, body=None, token=True, origin=True):
        headers = {'Content-Type': 'application/json'}
        if token:
            headers['X-Avatar-Token'] = self.server.token
        if origin:
            headers['Origin'] = self.base
        data = json.dumps(body).encode() if body is not None else None
        try:
            with urllib.request.urlopen(urllib.request.Request(self.base + path, data=data, headers=headers), timeout=5) as r:
                return r.status, r.headers, r.read()
        except urllib.error.HTTPError as error:
            return error.code, error.headers, error.read()

    def test_the_memory_api_needs_the_token(self):
        self.live.memory_store().add('self', 'fact', 'Miu sợ ma')
        for path in ('/api/live/memory', '/api/live/memory/export'):
            self.assertEqual(self.request(path, token=False)[0], 403)
        status, _, body = self.request('/api/live/memory?scope=self&q=so%20ma')
        self.assertEqual(status, 200)
        data = json.loads(body)
        self.assertEqual(([i['text'] for i in data['items']], data['status']['items']), (['Miu sợ ma'], 1))
        self.assertEqual(self.request('/api/live/memory?scope=viewer')[0], 400)
        status, headers, body = self.request('/api/live/memory/export')
        self.assertEqual((status, headers['Content-Disposition']), (200, 'attachment; filename="live-memory.json"'))
        self.assertEqual(json.loads(body)['items'][0]['text'], 'Miu sợ ma')

    def test_memory_actions_need_the_token_and_the_origin(self):
        item = self.live.memory_store().add('self', 'fact', 'Miu sợ ma')
        body = dict(action='memory_delete', ids=[item])
        self.assertEqual(self.request('/api/live', body, token=False)[0], 403)
        self.assertEqual(self.request('/api/live', body, origin=False)[0], 403)
        self.assertIn(item, self.live.long_store.items)
        status, _, data = self.request('/api/live', body)
        self.assertEqual((status, json.loads(data)), (200, dict(ok=True, result=1)))
        self.assertEqual(self.live.long_store.items, {})
        status, _, data = self.request('/api/live', dict(action='memory_clear', scope='all'))
        self.assertEqual(status, 400)
        self.assertIn('XÓA', json.loads(data)['error'])


if __name__ == '__main__':
    unittest.main()
