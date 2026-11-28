"""M12: the track log, every line the AI said and what it was answering (``data/track-log.sqlite3``).

One row per thing the AI said aloud: replies in the private chat, LIVE replies, waiting lines
("câu chờ"), self-talk when the room is quiet, greetings, gift and follow thanks, game lines.
Sentences of one answer are merged into one row; a waiting line said during that turn gets its
own row with the same ``turn``.

Why SQLite: appending a row is one small write (a JSON or Excel file would be rewritten or
grow without an index), one file holds years of lines in a few MB (~250 bytes a line), and the
time index answers "what was said on that day / to that viewer / containing that word" at once.
``tools/track_log.py`` reads it and exports Excel or CSV.

Columns:
    at_ms   when the line started (Unix ms)      mode    chat | live | simulation
    kind    reply | proactive | reminder | comment | gift | join | thanks | follow | share |
            idle | filler | game | read | system
    detail  finer kind (the idle segment: story, quiz…)
    viewer  viewer name(s)                       input   what the AI answered (question, comments)
    output  what the AI said                     done    1 heard to the end, 0 cut off
    ms      time spent speaking                  turn    groups the lines of one turn
"""
from collections import OrderedDict
from pathlib import Path
import sqlite3
import threading
import time

KINDS = ('reply', 'proactive', 'reminder', 'comment', 'gift', 'join', 'thanks', 'follow', 'share',
         'idle', 'filler', 'game', 'read', 'system')
MODES = ('chat', 'live', 'simulation')
TEXT_CHARS = 4000


class TrackLog:
    def __init__(self, path, wall=time.time):
        path = Path(path)
        if str(path) != ':memory:':
            path.parent.mkdir(parents=True, exist_ok=True)
        self.path, self.wall = path, wall
        self.lock = threading.Lock()
        self.db = sqlite3.connect(str(path), timeout=1, check_same_thread=False)
        try:
            self.db.executescript("""
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                CREATE TABLE IF NOT EXISTS lines (
                    id INTEGER PRIMARY KEY,
                    at_ms INTEGER NOT NULL,
                    mode TEXT NOT NULL,
                    kind TEXT NOT NULL,
                    detail TEXT,
                    viewer TEXT,
                    input TEXT,
                    output TEXT NOT NULL,
                    done INTEGER NOT NULL DEFAULT 1,
                    ms INTEGER,
                    turn INTEGER NOT NULL
                );
                CREATE INDEX IF NOT EXISTS lines_time ON lines(at_ms);
            """)
            self.next_turn = (self.db.execute('SELECT MAX(turn) FROM lines').fetchone()[0] or 0) + 1
        except Exception:
            self.db.close()
            raise
        self.turns = OrderedDict()  # turn key (row id, trace id) -> turn number
        self.last = None            # (turn, kind, row id) of the latest row, to merge sentences

    def _turn(self, key):
        if key is None:
            self.next_turn += 1
            return self.next_turn - 1
        if key not in self.turns:
            self.turns[key] = self.next_turn
            self.next_turn += 1
            while len(self.turns) > 64:
                self.turns.popitem(last=False)
        return self.turns[key]

    def line(self, output, *, mode='chat', kind='system', key=None, input='', viewer='', detail='',
             done=True, ms=None, at_ms=None):
        """Record one spoken line. The next sentence of the same turn and kind is appended to it."""
        output = ' '.join(str(output or '').split())[:TEXT_CHARS]
        if not output:
            return None
        mode = mode if mode in MODES else 'chat'
        kind = kind if kind in KINDS else 'system'
        at_ms = int(self.wall() * 1000) if at_ms is None else int(at_ms)
        ms = None if ms is None else int(ms)
        with self.lock, self.db:
            turn = self._turn(key)
            if self.last and self.last[:2] == (turn, kind):
                row = self.last[2]
                self.db.execute("UPDATE lines SET output = substr(output || ' ' || ?, 1, ?), done = ?, "
                                'ms = COALESCE(ms, 0) + COALESCE(?, 0) WHERE id = ?',
                                (output, TEXT_CHARS, int(bool(done)), ms, row))
                return row
            row = self.db.execute(
                'INSERT INTO lines(at_ms, mode, kind, detail, viewer, input, output, done, ms, turn) '
                'VALUES(?,?,?,?,?,?,?,?,?,?)',
                (at_ms, mode, kind, (detail or None) and str(detail)[:40], (viewer or None) and str(viewer)[:200],
                 (input or None) and str(input)[:TEXT_CHARS], output, int(bool(done)), ms, turn)).lastrowid
            self.last = (turn, kind, row)
            return row

    def query(self, *, since_ms=None, until_ms=None, mode=None, kind=None, viewer=None, text=None,
              limit=200, offset=0, oldest_first=False):
        """Rows as dicts, newest first unless ``oldest_first``. ``text`` searches input and output,
        ``viewer`` the viewer names (both case-insensitive, any part)."""
        where, params = [], []
        for column, value in (('at_ms >=', since_ms), ('at_ms <', until_ms)):
            if value is not None:
                where.append(f'{column} ?')
                params.append(int(value))
        for column, values in (('mode', mode), ('kind', kind)):
            if values:
                values = [values] if isinstance(values, str) else list(values)
                where.append(f'{column} IN ({",".join("?" * len(values))})')
                params.extend(values)
        if viewer:
            where.append("viewer LIKE ? ESCAPE '\\'")
            params.append(_like(viewer))
        if text:
            where.append("(output LIKE ? ESCAPE '\\' OR input LIKE ? ESCAPE '\\')")
            params.extend([_like(text)] * 2)
        sql = ('SELECT id, at_ms, mode, kind, detail, viewer, input, output, done, ms, turn FROM lines'
               + (' WHERE ' + ' AND '.join(where) if where else '')
               + f' ORDER BY at_ms {"ASC" if oldest_first else "DESC"}, id {"ASC" if oldest_first else "DESC"}'
               + ' LIMIT ? OFFSET ?')
        params += [int(limit), int(offset)]
        with self.lock:
            cursor = self.db.execute(sql, params)
            names = [c[0] for c in cursor.description]
            return [dict(zip(names, row)) for row in cursor]

    def stats(self):
        with self.lock:
            total, first, last = self.db.execute('SELECT COUNT(*), MIN(at_ms), MAX(at_ms) FROM lines').fetchone()
            kinds = self.db.execute('SELECT mode, kind, COUNT(*) FROM lines GROUP BY mode, kind ORDER BY 3 DESC').fetchall()
        size = sum(p.stat().st_size for p in self.path.parent.glob(self.path.name + '*') if p.is_file()) \
            if str(self.path) != ':memory:' else 0
        return dict(lines=total, first_ms=first, last_ms=last, bytes=size,
                    kinds=[dict(mode=m, kind=k, lines=n) for m, k, n in kinds])

    def close(self):
        with self.lock:
            self.db.close()


def _like(text):
    escaped = str(text).replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_')
    return f'%{escaped}%'


# -- the app's log: switched on by main(), opened on first line; a failure never interrupts speech
_LOG = None
_PATH = None  # None until ``start``: tests and tools that call speak() write nothing
_LOG_LOCK = threading.Lock()
LOG_PATH = Path(__file__).resolve().parent / 'data' / 'track-log.sqlite3'


def start(path=LOG_PATH):
    global _PATH
    with _LOG_LOCK:
        _PATH = Path(path)


def record(output, **fields):
    global _LOG
    try:
        with _LOG_LOCK:
            if _PATH is None:
                return None
            if _LOG is None:
                _LOG = TrackLog(_PATH)
            log = _LOG
        return log.line(output, **fields)
    except (sqlite3.Error, OSError, ValueError, TypeError) as error:
        import logging
        logging.getLogger(__name__).warning('Cannot write the track log: %s', error)
        return None


def close():
    global _LOG, _PATH
    with _LOG_LOCK:
        if _LOG is not None:
            _LOG.close()
            _LOG = None
        _PATH = None
