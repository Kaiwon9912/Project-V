"""Replay, deduplication, and viewer privacy regressions for LIVE storage."""
from dataclasses import replace
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest

from live_store import DAY_MS, LiveEvent, LiveStore


class LiveStoreTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.path = Path(folder.name) / 'live.sqlite3'
        self.now = 1793916010
        self.store = self.open_store()
        self.session = self.store.start_session('roomA')

    def open_store(self, secret='test-only-secret'):
        store = LiveStore(self.path, secret=secret, clock=lambda: self.now)
        self.addCleanup(store.close)
        return store

    def comment(self, text, platform_id=123, **kwargs):
        return self.store.event(self.session, 'comment', platform_id=platform_id, name='Cùng tên',
                                text=text, **kwargs)

    def test_fixture_streak_and_duplicate_backfill(self):
        fixture = Path(__file__).parent / 'tests/fixtures/live_replay.jsonl'
        events = [LiveEvent(**json.loads(line)) for line in fixture.read_text(encoding='utf-8').splitlines()]
        for event in events:
            normalized = replace(event, session_id=self.session, room_id='roomA')
            self.assertTrue(self.store.record(normalized))
        self.assertFalse(self.store.record(normalized))
        final = replace(events[4], session_id=self.session, room_id='roomA')
        self.assertFalse(self.store.record(replace(final, event_id='g4', is_backfill=True)))
        self.assertEqual(self.store.snapshot()['gift_receipts'], 1)
        self.assertEqual(self.store.snapshot()['gift_quantity'], 3)

    def test_gift_exact_dedupe_across_restart_and_anonymous_gifts(self):
        self.store.close()
        self.store = self.open_store(secret='')
        self.session = self.store.start_session('roomA')
        payload = {'gift_id': 1, 'repeat_count': 2}
        self.assertTrue(self.store.record(self.store.event(self.session, 'gift', message_id='receipt', payload=payload)))
        self.store.close()
        self.store = self.open_store(secret='')
        self.session = self.store.start_session('roomA')
        self.assertFalse(self.store.record(self.store.event(self.session, 'gift', message_id='receipt', payload=payload)))
        for _ in range(2):
            self.assertTrue(self.store.record(self.store.event(self.session, 'gift', payload=payload)))
        self.assertEqual(self.store.snapshot()['gift_receipts'], 3)
        self.assertEqual(self.store.snapshot()['gift_quantity'], 6)
        self.assertFalse(self.store.snapshot()['memory_available'])

    def test_shared_gift_message_id_does_not_block_finalization(self):
        for count in (1, 2, 3):
            progress = self.store.event(self.session, 'gift', message_id='same',
                                        payload={'gift_id': 1, 'repeat_count': count, 'streaking': True})
            self.assertTrue(self.store.record(progress))
            self.assertFalse(self.store.record(progress))
        final = self.store.event(self.session, 'gift', message_id='same',
                                 payload={'gift_id': 1, 'repeat_count': 3})
        self.assertTrue(self.store.record(final))
        self.assertFalse(self.store.record(final))
        self.assertEqual(self.store.snapshot()['gift_quantity'], 3)

    def test_consent_identity_and_erasure(self):
        self.assertEqual(self.store.record_result(self.comment('!remember game kinh dị')).reason, 'memory_not_enabled')
        self.assertEqual(self.store.record_result(self.comment('!memory on', 'mutable-name')).reason, 'identity_unavailable')
        event = self.comment('!memory on')
        self.assertEqual(self.store.record_result(event).reason, 'memory_enabled')
        fact = self.comment('!remember game kinh dị')
        self.assertEqual(self.store.record_result(fact).reason, 'memory_saved')
        self.assertFalse(self.store.record(fact))
        self.assertEqual(self.store.record_result(self.comment('!remember số điện thoại')).reason, 'memory_topic_invalid')
        self.assertEqual(self.store.facts(event.actor_id), ['game kinh dị'])
        self.assertFalse(self.store.seen_before(event.actor_id, self.session))
        self.assertEqual(self.store.facts(self.comment('hello', 456).actor_id), [])
        self.store.end_session(self.session)
        self.session = self.store.start_session('roomB')
        self.store.record(self.comment('secret raw text'))
        self.assertEqual(self.store.profiles()[0]['session_count'], 2)
        self.assertTrue(self.store.seen_before(event.actor_id, self.session))
        self.assertEqual(self.store.record_result(self.comment('!forgetme')).reason, 'memory_forgotten')
        self.assertEqual(self.store.facts(event.actor_id), [])
        self.assertFalse(self.store.seen_before(event.actor_id, self.session))
        self.assertEqual(self.store.profiles(), [])
        with sqlite3.connect(self.path) as db:
            self.assertIsNone(db.execute('SELECT actor_id FROM events WHERE actor_id IS NOT NULL').fetchone())
            self.assertNotIn('secret raw text', '\n'.join(db.iterdump()))
            self.assertNotIn('Cùng tên', '\n'.join(db.iterdump()))

    def test_backfill_never_runs_privacy_commands_and_facts_expire(self):
        self.assertEqual(self.store.record_result(self.comment('!memory on', backfill=True)).reason, 'backfill')
        self.assertEqual(self.store.profiles(), [])
        self.store.record(self.comment('!memory on'))
        event = self.comment('!remember đọc sách')
        self.store.record(event)
        self.assertEqual(self.store.facts(event.actor_id), ['đọc sách'])
        self.now += 91 * DAY_MS / 1000
        self.store.start_session('roomB')
        self.assertEqual(self.store.facts(event.actor_id), [])
        self.assertEqual(self.store.profiles(), [])
        self.assertEqual(self.store.snapshot()['events'], {})

    def test_metadata_checkpoint_can_resume_only_active_room(self):
        self.store.checkpoint_topic(self.session, {'focus': 'games', 'turn_count': 2})
        self.store.close()
        self.store = self.open_store()
        self.assertEqual(self.store.start_session('roomA', resume=True), self.session)
        self.assertEqual(self.store.load_topic(self.session), {'focus': 'games', 'turn_count': 2})
        self.store.end_session(self.session)
        next_session = self.store.start_session('roomA', resume=True)
        self.assertNotEqual(next_session, self.session)
        self.assertIsNone(self.store.load_topic(next_session))
