"""Normalized LIVE events, idempotent receipts, and consented viewer memory."""
from dataclasses import dataclass, field
import hashlib
import hmac
import json
import os
from pathlib import Path
import sqlite3
from threading import RLock
import time
import unicodedata
from uuid import uuid4


DAY_MS = 86_400_000
EVENT_TYPES = frozenset((
    'comment', 'gift', 'follow', 'share', 'join', 'like', 'subscribe',
    'game', 'operator', 'idle', 'disconnect', 'reconnect',
))
EVENT_SOURCES = frozenset(('tiktok', 'simulation', 'game', 'operator', 'timer', 'system'))
MEMORY_TOPICS = (
    'game kinh dị', 'game giải đố', 'game phiêu lưu', 'phim hoạt hình',
    'nhạc không lời', 'vẽ tranh', 'đọc sách', 'nấu ăn',
)


def _clean(value, limit):
    if value is None:
        return ''
    text = unicodedata.normalize('NFC', str(value)[:limit * 4])
    return ' '.join(''.join(' ' if char.isspace() else char for char in text
                            if char.isspace() or not unicodedata.category(char).startswith('C')).split())[:limit]


def _digest(*parts):
    encoded = json.dumps(parts, ensure_ascii=False, separators=(',', ':')).encode()
    return hashlib.sha256(encoded).hexdigest()


def _positive_int(value, maximum):
    if type(value) is int and 0 < value <= maximum:
        return value
    if isinstance(value, str) and 0 < len(value) <= 20 and value.isascii() and value.isdecimal():
        return _positive_int(int(value), maximum)
    return None


@dataclass(frozen=True)
class LiveEvent:
    event_id: str
    session_id: str
    type: str
    received_at_ms: int
    source: str = 'tiktok'
    room_id: str | None = None
    actor_id: str | None = None
    display_name: str | None = None
    text: str | None = None
    payload: dict = field(default_factory=dict)
    is_backfill: bool = False
    dedupe_confidence: str = 'none'
    schema_version: int = 1
    source_at_ms: int | None = None

    def __post_init__(self):
        if self.schema_version != 1 or self.source not in EVENT_SOURCES or self.type not in EVENT_TYPES:
            raise ValueError('Sự kiện LIVE không hợp lệ.')
        if not self.event_id or not self.session_id or type(self.received_at_ms) is not int:
            raise ValueError('Sự kiện LIVE thiếu ID hoặc thời điểm nhận.')
        if self.dedupe_confidence not in ('none', 'exact', 'heuristic'):
            raise ValueError('Loại nhận diện trùng sự kiện không hợp lệ.')

    @property
    def privacy_command(self):
        if self.type != 'comment':
            return ''
        text = (self.text or '').casefold()
        if text in ('!memory on', '!memory off', '!forgetme'):
            return text
        if text == '!remember' or text.startswith('!remember '):
            return '!remember'
        return ''


@dataclass(frozen=True)
class RecordResult:
    eligible: bool
    reason: str


class LiveStore:
    """SQLite WAL ledger. Mutations commit before the caller enqueues speech.

    Viewer names and raw comments only exist in transient normalized events.
    A short lock timeout lets the listener degrade when SQLite is busy.
    """

    def __init__(self, path, secret=None, clock=time.time):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self._secret = (os.environ.get('VIEWER_ID_HMAC_SECRET', '') if secret is None else secret).encode()
        self._clock = clock
        self._lock = RLock()
        self._rooms = {}
        self._closed = False
        self._db = sqlite3.connect(path, timeout=.02, check_same_thread=False)
        self._db.row_factory = sqlite3.Row
        try:
            self._db.executescript("""
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                PRAGMA foreign_keys=ON;
                CREATE TABLE IF NOT EXISTS sessions (
                    session_id TEXT PRIMARY KEY, room_id TEXT, started_at_ms INTEGER NOT NULL,
                    ended_at_ms INTEGER, topic_json TEXT
                );
                CREATE INDEX IF NOT EXISTS sessions_room ON sessions(room_id, ended_at_ms, started_at_ms);
                CREATE TABLE IF NOT EXISTS viewers (
                    actor_id TEXT PRIMARY KEY, first_seen_ms INTEGER NOT NULL, last_seen_ms INTEGER NOT NULL,
                    comments_total INTEGER NOT NULL DEFAULT 0, gift_events_total INTEGER NOT NULL DEFAULT 0,
                    gifts_quantity_total INTEGER NOT NULL DEFAULT 0
                );
                CREATE TABLE IF NOT EXISTS viewer_sessions (
                    actor_id TEXT NOT NULL REFERENCES viewers(actor_id) ON DELETE CASCADE,
                    session_id TEXT NOT NULL REFERENCES sessions(session_id) ON DELETE CASCADE,
                    PRIMARY KEY(actor_id, session_id)
                );
                CREATE TABLE IF NOT EXISTS opt_out (
                    actor_id TEXT PRIMARY KEY
                );
                CREATE TABLE IF NOT EXISTS events (
                    event_id TEXT PRIMARY KEY, session_id TEXT NOT NULL REFERENCES sessions(session_id),
                    actor_id TEXT, source TEXT NOT NULL, type TEXT NOT NULL, received_at_ms INTEGER NOT NULL,
                    backfill INTEGER NOT NULL, confidence TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS events_time ON events(received_at_ms);
                CREATE INDEX IF NOT EXISTS events_viewer ON events(actor_id);
                CREATE TABLE IF NOT EXISTS gift_receipts (
                    receipt_key TEXT PRIMARY KEY, event_id TEXT NOT NULL REFERENCES events(event_id) ON DELETE CASCADE,
                    gift_id INTEGER, quantity INTEGER, confidence TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS memories (
                    actor_id TEXT NOT NULL REFERENCES viewers(actor_id) ON DELETE CASCADE,
                    topic TEXT NOT NULL, source_event_id TEXT NOT NULL, expires_at_ms INTEGER NOT NULL,
                    PRIMARY KEY(actor_id, topic)
                );
            """)
            with self._db:
                # M11: the short- and long-term memory key of the connection ('live-<ms>').
                if 'memory_session' not in {row[1] for row in self._db.execute('PRAGMA table_info(sessions)')}:
                    self._db.execute('ALTER TABLE sessions ADD COLUMN memory_session TEXT')
                self._prune()
        except Exception:
            self._db.close()
            raise

    def _now(self):
        return int(self._clock() * 1000)

    def _prune(self):
        now = self._now()
        self._db.execute('DELETE FROM events WHERE received_at_ms < ?', (now - 7 * DAY_MS,))
        self._db.execute('DELETE FROM memories WHERE expires_at_ms <= ?', (now,))
        old = self._db.execute('SELECT actor_id FROM viewers WHERE last_seen_ms < ?', (now - 90 * DAY_MS,))
        for row in old.fetchall():
            self._erase(row['actor_id'])
        self._db.execute('UPDATE sessions SET topic_json = NULL WHERE ended_at_ms < ?', (now - 30 * DAY_MS,))
        self._db.execute(
            'DELETE FROM sessions WHERE COALESCE(ended_at_ms, started_at_ms) < ? '
            'AND NOT EXISTS (SELECT 1 FROM viewer_sessions WHERE viewer_sessions.session_id = sessions.session_id) '
            'AND NOT EXISTS (SELECT 1 FROM events WHERE events.session_id = sessions.session_id)',
            (now - 90 * DAY_MS,),
        )

    def start_session(self, room_id='', *, resume=False):
        room = _clean(room_id, 100)
        with self._lock, self._db:
            self._prune()
            if resume and room:
                previous = self._db.execute(
                    'SELECT session_id FROM sessions WHERE room_id = ? AND ended_at_ms IS NULL '
                    'AND started_at_ms >= ? ORDER BY started_at_ms DESC LIMIT 1', (room, self._now() - DAY_MS),
                ).fetchone()
                if previous:
                    session_id = previous['session_id']
                    self._rooms[session_id] = room
                    return session_id
            session_id = uuid4().hex
            self._db.execute('INSERT INTO sessions(session_id, room_id, started_at_ms) VALUES(?,?,?)',
                             (session_id, room, self._now()))
            self._rooms[session_id] = room
            return session_id

    def end_session(self, session_id):
        with self._lock, self._db:
            self._db.execute('UPDATE sessions SET ended_at_ms = ? WHERE session_id = ? AND ended_at_ms IS NULL',
                             (self._now(), session_id))
            self._rooms.pop(session_id, None)

    def actor(self, platform_id):
        number = _positive_int(platform_id, 2**64 - 1)
        if self._secret and number:
            return 'hmac:' + hmac.digest(self._secret, f'tiktok:{number}'.encode(), 'sha256').hex()
        return None

    def event(self, session_id, kind, *, message_id='', platform_id='', name='', text='', payload=None,
              backfill=False, source='tiktok', source_at_ms=None):
        room = self._rooms.get(session_id, '')
        native = _clean(message_id, 140)
        if native == '0':
            native = ''
        payload = dict(payload or {})
        # Some producers reuse the streak message ID across updates and finalization.
        # Progress must never reserve the ID that will gate the final receipt.
        stage = ('progress', payload.get('repeat_count')) if kind == 'gift' and payload.get('streaking') else None
        actor = self.actor(platform_id) if source == 'tiktok' else None
        return LiveEvent(
            _digest(source, room, kind, native, stage) if native else uuid4().hex,
            session_id, kind, self._now(), source, room or None, actor,
            _clean(name, 60) or None, _clean(text, 500) or None,
            payload, bool(backfill), 'exact' if native else 'none', source_at_ms=source_at_ms,
        )

    def record(self, event):
        return self.record_result(event).eligible

    def record_result(self, event):
        command = event.privacy_command
        actor = event.actor_id if event.source == 'tiktok' else None
        gift = event.type == 'gift' and not event.payload.get('streaking')
        now = self._now()
        with self._lock, self._db:
            known = actor and self._db.execute(
                'SELECT 1 FROM viewers WHERE actor_id = ? AND last_seen_ms >= ?',
                (actor, now - 90 * DAY_MS),
            ).fetchone()
            insert = self._db.execute(
                'INSERT OR IGNORE INTO events VALUES(?,?,?,?,?,?,?,?)',
                (event.event_id, event.session_id, actor if known else None, event.source, event.type,
                 event.received_at_ms, event.is_backfill, event.dedupe_confidence),
            )
            if not insert.rowcount:
                return RecordResult(False, 'duplicate')
            if gift:
                gift_id = _positive_int(event.payload.get('gift_id'), 2**63 - 1)
                quantity = _positive_int(event.payload.get('repeat_count'), 1_000_000)
                streak_key = _clean(event.payload.get('streak_key'), 140)
                exact_streak = bool(streak_key and event.room_id and streak_key != '0')
                receipt_key = _digest(event.source, event.room_id, 'streak', gift_id, streak_key) if exact_streak else event.event_id
                confidence = 'exact' if exact_streak else event.dedupe_confidence
                result = self._db.execute(
                    'INSERT OR IGNORE INTO gift_receipts VALUES(?,?,?,?,?)',
                    (receipt_key, event.event_id, gift_id, quantity, confidence),
                )
                if not result.rowcount:
                    return RecordResult(False, 'duplicate')
            if event.is_backfill:
                return RecordResult(False, 'backfill')
            if command:
                return RecordResult(False, self._apply_command(event, actor, known, now))
            if known:
                self._db.execute('INSERT OR IGNORE INTO viewer_sessions VALUES(?,?)', (actor, event.session_id))
                self._db.execute(
                    'UPDATE viewers SET last_seen_ms = ?, comments_total = comments_total + ?, '
                    'gift_events_total = gift_events_total + ?, gifts_quantity_total = gifts_quantity_total + ? '
                    'WHERE actor_id = ?',
                    (now, event.type == 'comment', gift, (quantity or 0) if gift else 0, actor),
                )
            return RecordResult(True, 'recorded')

    def _apply_command(self, event, actor, known, now):
        if not actor:
            return 'identity_unavailable'
        if event.privacy_command in ('!forgetme', '!memory off'):
            self._erase(actor)
            self._db.execute('INSERT OR IGNORE INTO opt_out VALUES(?)', (actor,))
            return 'memory_forgotten'
        if event.privacy_command == '!memory on':
            self._db.execute('DELETE FROM opt_out WHERE actor_id = ?', (actor,))
            if not known:
                self._erase(actor)
            self._db.execute(
                'INSERT INTO viewers(actor_id, first_seen_ms, last_seen_ms) VALUES(?,?,?) '
                'ON CONFLICT(actor_id) DO UPDATE SET last_seen_ms=excluded.last_seen_ms',
                (actor, now, now),
            )
            self._db.execute('INSERT OR IGNORE INTO viewer_sessions VALUES(?,?)', (actor, event.session_id))
            return 'memory_enabled'
        if not known:
            return 'memory_not_enabled'
        topic = (event.text or '').casefold().removeprefix('!remember').strip()
        if topic not in MEMORY_TOPICS:
            return 'memory_topic_invalid'
        self._db.execute(
            'INSERT INTO memories VALUES(?,?,?,?) ON CONFLICT(actor_id, topic) DO UPDATE SET '
            'source_event_id=excluded.source_event_id, expires_at_ms=excluded.expires_at_ms',
            (actor, topic, event.event_id, now + 90 * DAY_MS),
        )
        self._db.execute('UPDATE viewers SET last_seen_ms = ? WHERE actor_id = ?', (now, actor))
        self._db.execute('INSERT OR IGNORE INTO viewer_sessions VALUES(?,?)', (actor, event.session_id))
        return 'memory_saved'

    def _erase(self, actor_id):
        self._db.execute('UPDATE events SET actor_id = NULL WHERE actor_id = ?', (actor_id,))
        self._db.execute('DELETE FROM viewers WHERE actor_id = ?', (actor_id,))

    def forget(self, actor_id):
        with self._lock, self._db:
            exists = self._db.execute('SELECT 1 FROM viewers WHERE actor_id = ?', (actor_id,)).fetchone()
            if not exists:
                return False
            self._erase(actor_id)
            self._db.execute('INSERT OR IGNORE INTO opt_out VALUES(?)', (actor_id,))
            return True

    def facts(self, actor_id):
        if not actor_id:
            return []
        with self._lock:
            return [row['topic'] for row in self._db.execute(
                'SELECT topic FROM memories JOIN viewers USING(actor_id) WHERE actor_id = ? AND expires_at_ms > ? '
                'AND last_seen_ms >= ? ORDER BY expires_at_ms DESC, topic LIMIT 3',
                (actor_id, self._now(), self._now() - 90 * DAY_MS),
            )]

    def seen_before(self, actor_id, session_id):
        with self._lock:
            return self._db.execute(
                'SELECT 1 FROM viewer_sessions WHERE actor_id = ? AND session_id != ? LIMIT 1',
                (actor_id, session_id),
            ).fetchone() is not None

    def profiles(self):
        with self._lock:
            rows = self._db.execute(
                'SELECT viewers.*, (SELECT COUNT(*) FROM viewer_sessions s WHERE s.actor_id = viewers.actor_id) '
                'AS session_count FROM viewers WHERE last_seen_ms >= ? ORDER BY last_seen_ms DESC LIMIT 100',
                (self._now() - 90 * DAY_MS,),
            )
            return [dict(row, facts=self.facts(row['actor_id'])) for row in rows]

    def checkpoint_topic(self, session_id, topic):
        """Store director-owned metadata only. Keep viewer quotes and facts out of checkpoints."""
        data = json.dumps(topic, ensure_ascii=False)
        if len(data) > 4096:
            raise ValueError('Checkpoint chủ đề LIVE quá dài.')
        with self._lock, self._db:
            self._db.execute('UPDATE sessions SET topic_json = ? WHERE session_id = ?', (data, session_id))

    def load_topic(self, session_id):
        with self._lock:
            row = self._db.execute('SELECT topic_json FROM sessions WHERE session_id = ?', (session_id,)).fetchone()
            return json.loads(row['topic_json']) if row and row['topic_json'] else None

    # -- the Memory tab: sessions (M11) ---------------------------------------------------------
    def set_memory_session(self, session_id, memory_session):
        with self._lock, self._db:
            self._db.execute('UPDATE sessions SET memory_session = ? WHERE session_id = ?',
                             (memory_session, session_id))

    def sessions(self):
        """Every kept session (one per press of Connect), newest first, with its event counts."""
        with self._lock:
            rows = [dict(row) for row in self._db.execute(
                'SELECT session_id, room_id, started_at_ms, ended_at_ms, memory_session FROM sessions '
                'ORDER BY started_at_ms DESC')]
            counts = {}
            for row in self._db.execute('SELECT session_id, type, COUNT(*) AS n FROM events GROUP BY session_id, type'):
                counts.setdefault(row['session_id'], {})[row['type']] = row['n']
            viewers = dict(self._db.execute('SELECT session_id, COUNT(*) FROM viewer_sessions GROUP BY session_id'))
        for row in rows:
            row['events'] = counts.get(row['session_id'], {})
            row['viewers'] = viewers.get(row['session_id'], 0)
        return rows

    def delete_session(self, session_id, keep_row=False):
        """Forget one session: its events (and gift receipts), the viewer facts learned from them,
        its viewer links and viewers seen only in it. ``keep_row`` keeps the session itself, for
        the one still connected. Opt-outs are kept: they are a viewer's choice, not memory."""
        with self._lock, self._db:
            if not self._db.execute('SELECT 1 FROM sessions WHERE session_id = ?', (session_id,)).fetchone():
                return None
            self._db.execute('DELETE FROM memories WHERE source_event_id IN '
                             '(SELECT event_id FROM events WHERE session_id = ?)', (session_id,))
            events = self._db.execute('DELETE FROM events WHERE session_id = ?', (session_id,)).rowcount
            self._db.execute('DELETE FROM viewer_sessions WHERE session_id = ?', (session_id,))
            self._db.execute('DELETE FROM viewers WHERE actor_id NOT IN (SELECT actor_id FROM viewer_sessions)')
            if keep_row:
                self._db.execute('UPDATE sessions SET topic_json = NULL WHERE session_id = ?', (session_id,))
            else:
                self._db.execute('DELETE FROM sessions WHERE session_id = ?', (session_id,))
            return events

    def wipe(self, keep=()):
        """Forget every session, event, viewer and viewer fact (reset). Sessions in ``keep`` stay
        empty; opt-outs stay."""
        with self._lock, self._db:
            for table in ('memories', 'gift_receipts', 'events', 'viewer_sessions', 'viewers'):
                self._db.execute(f'DELETE FROM {table}')
            marks = ','.join('?' * len(keep))
            self._db.execute('DELETE FROM sessions' + (f' WHERE session_id NOT IN ({marks})' if keep else ''),
                             tuple(keep))
        with self._lock:
            self._db.execute('VACUUM')

    def snapshot(self):
        with self._lock:
            counts = dict(self._db.execute('SELECT type, COUNT(*) FROM events GROUP BY type'))
            receipts = self._db.execute('SELECT COUNT(*), COALESCE(SUM(quantity), 0) FROM gift_receipts').fetchone()
            return {'events': counts, 'gift_receipts': receipts[0], 'gift_quantity': receipts[1],
                    'memory_available': bool(self._secret)}

    def close(self):
        with self._lock:
            if not self._closed:
                self._db.close()
                self._closed = True
