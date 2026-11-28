"""Tier 3 of the memory plan (M8.3): the long-term store, embeddings and hybrid recall.

- ``LongTermMemory``: ``memory_items`` in ``data/live-memory.sqlite3`` (the file of
  ``live_memory.MemoryJournal``) with an FTS5 index. Three scopes only: ``self`` (what the
  character said about itself), ``room`` (shared jokes, promises) and ``episode`` (one summary
  per past LIVE). There is no column for a viewer: nothing here names one.
- ``Embedder``: vectors from an Ollama embedding model (``bge-m3``). A query never waits
  longer than ``deadline`` seconds, counted from when the text was first requested (comments
  are requested on arrival). A late or failed vector means that turn uses words only.
  The outcome for a text is fixed for a minute, so the same comments always build the same
  prompt (``LiveReplyAhead`` compares prompts to reuse a reply prepared ahead).
- ``recall``: session notes and long-term items, ranked by words (FTS5 BM25 for items, shared
  content words for notes) and by meaning (cosine), fused by reciprocal rank. An item offered
  in the last 10 minutes or 3 lines is left out. Use counts are written only once the line
  that used the item has been heard (``LongBinding.mark_used``).
- ``consolidate`` (M8.4): when a TikTok session ends, one summary (``episode``) and facts with
  evidence in what the AI said, never a viewer's name, merged with what is already stored and
  written in one transaction; then old items are cleaned up.

Thresholds come from ``tools/calibrate_embedding.py`` with bge-m3 (17/11/2026).
"""
from collections import OrderedDict
from concurrent.futures import ThreadPoolExecutor
import math
import os
from pathlib import Path
import re
import sqlite3
from threading import Lock, RLock
import time

import numpy as np

from live_context import ago, line
from live_memory import SENTENCES, WORDS, jaccard, key, nfc, note_score, note_terms, words

SCOPES = ('self', 'room', 'episode')
KINDS = ('fact', 'preference', 'joke', 'promise', 'summary')
ABOUT = dict(self='self', room='room', episode='past_live')
ITEM_CHARS = 200
SAME_COSINE = .80     # M8.4: two items this close are one fact (plan estimate was 0.88)


def unit(vector):
    vector = np.asarray(vector, dtype=np.float32)
    norm = float(np.linalg.norm(vector))
    return vector / norm if norm > 0 and math.isfinite(norm) else None


def text_key(text):
    return ' '.join(nfc(text).split())[:500]


def ollama_embed(model, host=None, keep_alive='30m', options=None, timeout=10):
    """``embed(texts) -> vectors`` through Ollama. One fixed configuration: changing the
    options (GPU/CPU) makes Ollama reload the model, which takes seconds."""
    import ollama
    client = ollama.Client(host=host or os.getenv('OLLAMA_HOST', 'http://127.0.0.1:11434'), timeout=timeout)

    def embed(texts):
        return client.embed(model=model, input=list(texts), keep_alive=keep_alive, options=options,
                            truncate=True)['embeddings']
    return embed


class Embedder:
    """Vectors for short texts, cached by text. ``embed(texts)`` returns one vector per text."""
    CACHE = 1024
    DECIDED = 512
    DECIDED_S = 60        # a text's outcome (vector or none) is fixed this long
    RETRY_S = 30          # after an error, no new request for this long
    BATCH = 16

    def __init__(self, embed, model='bge-m3', deadline_ms=150, clock=time.monotonic):
        self.embed, self.model, self.clock = embed, model, clock
        self.deadline = deadline_ms / 1000
        self.lock = Lock()
        self.vectors = OrderedDict()    # text → unit vector
        self.pending = {}               # text → (future, requested at)
        self.decided = OrderedDict()    # text → (vector or None, decided at)
        self.down_until = float('-inf')
        self.error = ''
        self.stats = dict(used=0, fallback=0, errors=0, embedded=0, last_ms=None)
        self.queries = ThreadPoolExecutor(max_workers=1, thread_name_prefix='live-embed')
        self.batches = ThreadPoolExecutor(max_workers=1, thread_name_prefix='live-embed-batch')

    def __deepcopy__(self, memo):
        return self  # shared by the director's preview copy: a cache, not session state

    @property
    def available(self):
        return self.clock() >= self.down_until

    def _run(self, texts):
        started = time.perf_counter()
        try:
            vectors = self.embed(texts)
            if len(vectors) != len(texts):
                raise ValueError('embedding count mismatch')
        except Exception as error:
            with self.lock:
                self.stats['errors'] += 1
                self.error = f'{type(error).__name__}: {error}'[:200]
                self.down_until = self.clock() + self.RETRY_S
                for text in texts:
                    self.pending.pop(text, None)
            raise
        with self.lock:
            self.stats['last_ms'] = round((time.perf_counter() - started) * 1000, 1)
            self.stats['embedded'] += len(texts)
            self.error = ''
            for text, vector in zip(texts, vectors):
                self.pending.pop(text, None)
                vector = unit(vector)
                if vector is not None:
                    self.vectors[text] = vector
                    self.vectors.move_to_end(text)
            while len(self.vectors) > self.CACHE:
                self.vectors.popitem(last=False)
        return vectors

    def prefetch(self, texts, background=False):
        """Start embedding texts not cached yet. ``background`` uses the batch worker, so a
        reply's query never queues behind it."""
        if isinstance(texts, str):
            texts = [texts]
        with self.lock:
            if self.clock() < self.down_until:
                return
            wanted = list(dict.fromkeys(t for t in map(text_key, texts)
                                        if t and t not in self.vectors and t not in self.pending))
            pool = self.batches if background else self.queries
            for start in range(0, len(wanted), self.BATCH if background else 1):
                group = wanted[start:start + (self.BATCH if background else 1)]
                future = pool.submit(self._run, group)
                for text in group:
                    self.pending[text] = (future, self.clock())

    def cached(self, text):
        """The vector if it is ready; never waits."""
        with self.lock:
            return self.vectors.get(text_key(text))

    def settle(self, text):
        """The vector for a query, waiting at most until ``deadline`` after it was first
        requested; None (use words only) when it is late or failed. Fixed for ``DECIDED_S``."""
        text = text_key(text)
        if not text:
            return None
        now = self.clock()
        with self.lock:
            decided = self.decided.get(text)
            if decided is not None and (decided[0] is not None or now - decided[1] < self.DECIDED_S):
                return decided[0]
        self.prefetch(text)
        with self.lock:
            vector = self.vectors.get(text)
            future, requested = self.pending.get(text, (None, now))
        if vector is None and future is not None:
            try:
                future.result(timeout=max(0.0, self.deadline - (self.clock() - requested)))
            except Exception:
                pass
        with self.lock:
            vector = self.vectors.get(text)
            self.decided[text] = (vector, now)
            self.decided.move_to_end(text)
            while len(self.decided) > self.DECIDED:
                self.decided.popitem(last=False)
            self.stats['used' if vector is not None else 'fallback'] += 1
        return vector

    def wait(self, text, timeout):
        """M10: the vector of ``text``, waiting at most ``timeout`` s; None when late or failed.
        Unlike ``settle`` it records nothing, so a late answer here never blanks later recall."""
        text = text_key(text)
        if not text:
            return None
        self.prefetch(text)
        with self.lock:
            vector = self.vectors.get(text)
            future = None if vector is not None else self.pending.get(text, (None, 0))[0]
        if future is not None:
            try:
                future.result(timeout=max(0.0, timeout))
            except Exception:
                pass
            with self.lock:
                vector = self.vectors.get(text)
        return vector

    def embed_now(self, texts):
        """Blocking vectors for a background job (no deadline). Raises on errors."""
        return [unit(v) for v in self._run([text_key(t) for t in texts])]

    def background(self, function, *args):
        return self.batches.submit(function, *args)

    def warm(self):
        """Load the model before the first comment: right after a (re)load, queries were late
        for a few seconds in measurements on this machine."""
        try:
            self.embed_now(['xin chào'])
            return True
        except Exception:
            return False

    def snapshot(self):
        with self.lock:
            return dict(model=self.model, ready=self.clock() >= self.down_until, error=self.error,
                        deadline_ms=round(self.deadline * 1000), cached=len(self.vectors), **self.stats)

    def close(self):
        for pool in (self.queries, self.batches):
            pool.shutdown(wait=False, cancel_futures=True)


def query_vector(embedder, texts):
    """One vector for the comments being answered: the mean of each comment's vector."""
    if embedder is None:
        return None
    vectors = [v for v in (embedder.settle(t) for t in texts if str(t or '').strip()) if v is not None]
    return unit(np.sum(vectors, axis=0)) if vectors else None


class LongTermMemory:
    """The long-term store. Items are cached in RAM; the database is the source of truth."""
    MAX_ITEMS = 500

    def __init__(self, path, wall=time.time):
        if str(path) != ':memory:':
            Path(path).parent.mkdir(parents=True, exist_ok=True)
        self.wall = wall
        self.lock = RLock()
        self.db = sqlite3.connect(str(path), timeout=.5, check_same_thread=False)
        try:
            self.db.executescript("""
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                PRAGMA secure_delete=ON;
                CREATE TABLE IF NOT EXISTS memory_items (
                    id INTEGER PRIMARY KEY,
                    scope TEXT NOT NULL, kind TEXT NOT NULL, text TEXT NOT NULL, keywords TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'active', embedding BLOB, embed_model TEXT,
                    pinned INTEGER NOT NULL DEFAULT 0, importance REAL NOT NULL DEFAULT 0.5,
                    source_session TEXT, created_ms INTEGER, updated_ms INTEGER,
                    last_used_ms INTEGER, use_count INTEGER NOT NULL DEFAULT 0, expires_ms INTEGER
                );
                CREATE VIRTUAL TABLE IF NOT EXISTS memory_fts USING fts5(
                    text, keywords, content='memory_items', content_rowid='id',
                    tokenize='unicode61 remove_diacritics 2');
                CREATE TRIGGER IF NOT EXISTS memory_items_ai AFTER INSERT ON memory_items BEGIN
                    INSERT INTO memory_fts(rowid, text, keywords) VALUES(new.id, new.text, new.keywords);
                END;
                CREATE TRIGGER IF NOT EXISTS memory_items_ad AFTER DELETE ON memory_items BEGIN
                    INSERT INTO memory_fts(memory_fts, rowid, text, keywords) VALUES('delete', old.id, old.text, old.keywords);
                END;
                CREATE TRIGGER IF NOT EXISTS memory_items_au AFTER UPDATE OF text, keywords ON memory_items BEGIN
                    INSERT INTO memory_fts(memory_fts, rowid, text, keywords) VALUES('delete', old.id, old.text, old.keywords);
                    INSERT INTO memory_fts(rowid, text, keywords) VALUES(new.id, new.text, new.keywords);
                END;
            """)
            self.items = {}
            self._load()
        except Exception:
            self.db.close()
            raise

    def _now_ms(self):
        return int(self.wall() * 1000)

    def _load(self):
        with self.lock:
            rows = self.db.execute('SELECT id, scope, kind, text, status, embedding, embed_model, pinned, '
                                   'importance, created_ms, last_used_ms, use_count, expires_ms, '
                                   'source_session, updated_ms FROM memory_items').fetchall()
            self.items = {}
            for row in rows:
                self._cache(*row)
            self._matrix = None

    def _cache(self, id, scope, kind, text, status, embedding, embed_model, pinned, importance,
               created_ms, last_used_ms, use_count, expires_ms, source_session=None, updated_ms=None):
        vector = np.frombuffer(embedding, dtype=np.float32).copy() if embedding else None
        self.items[id] = dict(id=id, scope=scope, kind=kind, text=text, status=status, terms=note_terms(text),
                              vector=vector, embed_model=embed_model, pinned=bool(pinned),
                              importance=float(importance), created_ms=created_ms or 0,
                              last_used_ms=last_used_ms, use_count=use_count, expires_ms=expires_ms,
                              source_session=source_session, updated_ms=updated_ms or created_ms or 0)

    @staticmethod
    def keywords(text):
        """Accent-free words, with đ as d: "do an" finds "đồ ăn" (FTS5 keeps đ apart from d)."""
        return ' '.join(dict.fromkeys(key(w) for w in words(text)))

    def add(self, scope, kind, text, *, importance=.5, pinned=False, status='active', source_session=None,
            expires_ms=None):
        text = line(nfc(text).strip(), ITEM_CHARS)
        if scope not in SCOPES or kind not in KINDS or not text or status not in ('active', 'pending'):
            raise ValueError('memory item: invalid scope, kind, status or text')
        now = self._now_ms()
        with self.lock, self.db:
            cursor = self.db.execute(
                'INSERT INTO memory_items(scope, kind, text, keywords, status, pinned, importance, source_session, '
                'created_ms, updated_ms, expires_ms) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (scope, kind, text, self.keywords(text), status, int(pinned), float(importance), source_session,
                 now, now, expires_ms))
            self._cache(cursor.lastrowid, scope, kind, text, status, None, None, pinned, importance, now, None, 0,
                        expires_ms, source_session, now)
            self._matrix = None
            return cursor.lastrowid

    def apply(self, adds=(), updates=(), deletes=()):
        """Write a consolidation in one transaction: all of it or nothing, so an error or a crash
        midway leaves the store as it was. ``adds``: dicts of ``add`` arguments (with ``scope``,
        ``kind``, ``text``); ``updates``: (id, dict of text/kind/status/source_session); a new
        text clears the item's vector. Returns the ids of the added items, in order."""
        rows = []
        for a in adds:
            text = line(nfc(a['text']).strip(), ITEM_CHARS)
            status = a.get('status', 'active')
            if a['scope'] not in SCOPES or a['kind'] not in KINDS or not text or status not in ('active', 'pending'):
                raise ValueError('memory item: invalid scope, kind, status or text')
            rows.append((a['scope'], a['kind'], text, self.keywords(text), status, int(a.get('pinned', False)),
                         float(a.get('importance', .5)), a.get('source_session'), a.get('expires_ms')))
        now = self._now_ms()
        with self.lock:
            try:
                with self.db:
                    ids = []
                    for row in rows:
                        ids.append(self.db.execute(
                            'INSERT INTO memory_items(scope, kind, text, keywords, status, pinned, importance, '
                            'source_session, expires_ms, created_ms, updated_ms) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                            row + (now, now)).lastrowid)
                    for item_id, change in updates:
                        item = self.items.get(item_id)
                        if item is None:
                            continue
                        text = line(nfc(change.get('text', item['text'])).strip(), ITEM_CHARS)
                        kind, status = change.get('kind', item['kind']), change.get('status', item['status'])
                        if kind not in KINDS or not text or status not in ('active', 'pending'):
                            raise ValueError('memory item: invalid kind, status or text')
                        cleared = text != item['text']
                        self.db.execute(
                            'UPDATE memory_items SET text = ?, keywords = ?, kind = ?, status = ?, pinned = ?, '
                            'source_session = ?, updated_ms = ?, embedding = CASE WHEN ? THEN NULL ELSE embedding END, '
                            'embed_model = CASE WHEN ? THEN NULL ELSE embed_model END WHERE id = ?',
                            (text, self.keywords(text), kind, status, int(change.get('pinned', item['pinned'])),
                             change.get('source_session', item['source_session']), now, cleared, cleared, item_id))
                    for item_id in deletes:
                        self.db.execute('DELETE FROM memory_items WHERE id = ?', (int(item_id),))
            finally:
                self._load()  # the cache always matches what the database holds
            if deletes:
                self._erase()
        return ids

    def delete(self, ids):
        ids = [int(i) for i in ids]
        with self.lock:
            with self.db:
                removed = sum(self.db.execute('DELETE FROM memory_items WHERE id = ?', (i,)).rowcount for i in ids)
            for i in ids:
                self.items.pop(i, None)
            self._matrix = None
            if removed:
                self._erase()
        return removed

    def _erase(self, vacuum=False):
        """Deleted text must not stay readable in the file: the FTS index keeps old segments
        until they are merged, and the WAL keeps old pages until a checkpoint. With
        ``secure_delete`` the freed pages are zeroed; ``vacuum`` also shrinks the file."""
        self.db.execute("INSERT INTO memory_fts(memory_fts) VALUES('optimize')")
        self.db.commit()
        if vacuum:
            self.db.execute('VACUUM')
        self.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')

    # -- the Memory tab (M8.5) ----------------------------------------------------------------
    def latest_session(self):
        """The session consolidated last: its items are marked "new" for a quick review."""
        with self.lock:
            sessions = [(i['updated_ms'], i['source_session']) for i in self.items.values()
                        if str(i['source_session'] or '').startswith('live-')]
            return max(sessions)[1] if sessions else None

    def search(self, text):
        """Ids of items containing every word of ``text`` (prefix match, accents ignored)."""
        terms = [key(w) for w in words(text)][:8]
        if not terms:
            return None
        query = ' AND '.join(f'"{t}"*' for t in terms)
        with self.lock:
            try:
                return {i for (i,) in self.db.execute('SELECT rowid FROM memory_fts WHERE memory_fts MATCH ?', (query,))}
            except sqlite3.Error:
                return set()

    def public(self, item, latest=None, model=None):
        return dict(id=item['id'], scope=item['scope'], kind=item['kind'], text=item['text'], status=item['status'],
                    pinned=item['pinned'], importance=item['importance'], source_session=item['source_session'],
                    created_ms=item['created_ms'], updated_ms=item['updated_ms'], last_used_ms=item['last_used_ms'],
                    use_count=item['use_count'], expires_ms=item['expires_ms'],
                    vector=item['vector'] is not None and (model is None or item['embed_model'] == model),
                    new=latest is not None and item['source_session'] == latest)

    def query(self, scope='', status='', text='', latest_only=False, offset=0, limit=50, model=None):
        """One page of items for the Memory tab, newest first."""
        with self.lock:
            latest = self.latest_session()
            found = self.search(text) if text.strip() else None
            items = [i for i in self.items.values()
                     if (found is None or i['id'] in found) and (not scope or i['scope'] == scope)
                     and (not status or i['status'] == status) and (not latest_only or i['source_session'] == latest)]
            items.sort(key=lambda i: (i['updated_ms'], i['id']), reverse=True)
            return dict(total=len(items), offset=offset, latest_session=latest,
                        items=[self.public(i, latest, model) for i in items[offset:offset + limit]])

    def change(self, item_id, **change):
        """Edit, pin or approve one item (operator). A new text drops the old vector."""
        if int(item_id) not in self.items:
            raise KeyError(item_id)
        self.apply(updates=[(int(item_id), change)])
        return self.items[int(item_id)]

    def clear(self, scope='all'):
        """Delete a whole scope, or everything (then the file is also vacuumed)."""
        if scope != 'all' and scope not in SCOPES:
            raise ValueError('memory scope')
        with self.lock:
            with self.db:
                removed = self.db.execute('DELETE FROM memory_items' + ('' if scope == 'all' else ' WHERE scope = ?'),
                                          () if scope == 'all' else (scope,)).rowcount
            self._load()
            self._erase(vacuum=scope == 'all')
        return removed

    def export(self):
        with self.lock:
            latest = self.latest_session()
            return [self.public(i, latest) for i in sorted(self.items.values(), key=lambda i: i['id'])]

    def active(self, now_ms=None):
        now_ms = self._now_ms() if now_ms is None else now_ms
        with self.lock:
            return [item for item in self.items.values() if item['status'] == 'active'
                    and (item['expires_ms'] is None or item['expires_ms'] > now_ms)]

    def bm25(self, terms, limit=10):
        """Active item ids matching any of ``terms`` (accent-free keys), best BM25 first."""
        singles = [t for t in terms if ' ' not in t and t.isalnum()]
        if not singles:
            return []
        query = ' OR '.join(f'"{t}"' for t in sorted(singles))
        with self.lock:
            try:
                rows = self.db.execute(
                    'SELECT rowid FROM memory_fts WHERE memory_fts MATCH ? ORDER BY bm25(memory_fts) LIMIT ?',
                    (query, limit * 3)).fetchall()
            except sqlite3.Error:
                return []
            return [i for (i,) in rows if self.items.get(i, {}).get('status') == 'active'][:limit]

    def vectors(self, model):
        """(ids, matrix) of active items with a vector from ``model``; cached until a change."""
        with self.lock:
            if self._matrix is None or self._matrix[0] != model:
                rows = [(i['id'], i['vector']) for i in self.active()
                        if i['vector'] is not None and i['embed_model'] == model]
                self._matrix = (model, [r[0] for r in rows],
                                np.stack([r[1] for r in rows]) if rows else np.zeros((0, 1), np.float32))
            return self._matrix[1], self._matrix[2]

    def missing_vectors(self, model):
        with self.lock:
            return [(i['id'], i['text']) for i in self.items.values()
                    if i['vector'] is None or i['embed_model'] != model]

    def set_vectors(self, model, pairs):
        with self.lock, self.db:
            for item_id, vector in pairs:
                if item_id not in self.items or vector is None:
                    continue
                vector = np.asarray(vector, dtype=np.float32)
                self.db.execute('UPDATE memory_items SET embedding = ?, embed_model = ? WHERE id = ?',
                                (vector.tobytes(), model, item_id))
                self.items[item_id].update(vector=vector, embed_model=model)
            self._matrix = None

    def fill_vectors(self, embedder):
        """Background: vectors for items that have none from the current model."""
        done = 0
        for start in range(0, len(missing := self.missing_vectors(embedder.model)), Embedder.BATCH):
            group = missing[start:start + Embedder.BATCH]
            vectors = embedder.embed_now([text for _, text in group])
            self.set_vectors(embedder.model, [(item_id, v) for (item_id, _), v in zip(group, vectors)])
            done += len(group)
        return done

    def mark_used(self, ids, now_ms=None):
        now_ms = self._now_ms() if now_ms is None else now_ms
        with self.lock, self.db:
            for item_id in ids:
                if item_id in self.items:
                    self.db.execute('UPDATE memory_items SET last_used_ms = ?, use_count = use_count + 1 '
                                    'WHERE id = ?', (now_ms, item_id))
                    self.items[item_id]['last_used_ms'] = now_ms
                    self.items[item_id]['use_count'] += 1

    def bind(self):
        return LongBinding(self)

    def snapshot(self, model=None):
        with self.lock:
            active = self.active()
            return dict(items=len(self.items), active=len(active),
                        vectors=sum(1 for i in active if i['vector'] is not None
                                    and (model is None or i['embed_model'] == model)))

    def close(self):
        with self.lock:
            self.db.close()


class LongBinding:
    """The director's handle on the store. ``used`` (item → turn) is this session's reuse
    penalty. A deep copy (the preview projection) reads the same store but never writes."""

    def __init__(self, store, writable=True):
        self.store, self.writable = store, writable
        self.used = {}

    def __deepcopy__(self, memo):
        clone = LongBinding(self.store, writable=False)
        clone.used = dict(self.used)
        return clone

    def mark_used(self, ids, turn):
        for item_id in ids:
            self.used[item_id] = turn
        if self.writable and ids:
            try:
                self.store.mark_used(ids)
            except sqlite3.Error:
                pass  # the count is a statistic: a locked database must not stop the LIVE


# -- Recall: what goes into the prompt's ``memory`` field ----------------------------------
RRF_K = 2              # rank 1 of one list scores 1/2, rank 2 scores 1/3 …
COSINE_MIN = .70       # calibrated with bge-m3 (plan estimate was 0.55: different pairs reached 0.69)
CANDIDATES = 10
REUSE_S, REUSE_TURNS = 600, 3


# "What happened last time?" shares no content word with the episode that answers it.
PAST_CUES = re.compile(r'(?<!\w)(hom qua|hom truoc|hom bua|bua truoc|bua qua|buoi truoc|lan truoc|live truoc|'
                       r'tuan truoc|buoi live truoc|toi qua)(?!\w)')


def days_ago(ms, now_ms):
    days = max(0, int((now_ms - ms) // 86_400_000))
    return 'hôm nay' if days == 0 else 'hôm qua' if days == 1 else f'{days} ngày trước'


def recall(query, vector, notes, long=None, embedder=None, *, now, turn, now_ms=None, count=2, chars=300,
           skip=(), min_score=2):
    """Session notes and long-term items for ``query``, best first, ≤ ``chars`` characters.

    Three ranked lists are fused (reciprocal rank): notes by shared content words, items by
    FTS5 BM25, and both by cosine with ``vector`` (when there is one). A candidate found by
    words needs ``min_score`` shared content (as in M8.2); one found only by meaning needs a
    cosine of ``COSINE_MIN``. Ties go to importance and newer items.
    """
    names = {key(w) for name in skip for w in words(name)}
    terms = note_terms(query) - names
    past = long is not None and bool(PAST_CUES.search(' '.join(key(w) for w in words(query))))
    if count <= 0 or (not terms and vector is None and not past):
        return []
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    candidates = {}

    # Offered for one of the last REUSE_TURNS lines (or REUSE_S seconds): left out.
    note_pool = [n for n in notes.items if n['used_at'] is None or (
        now - n['used_at'] >= notes.REUSE_S and notes.turn - n['used_turn'] > notes.REUSE_TURNS)]
    item_pool = {}
    if long is not None:
        for item in long.store.active(now_ms):
            used_turn = long.used.get(item['id'])
            if used_turn is not None and turn - used_turn <= REUSE_TURNS:
                continue
            if item['last_used_ms'] is not None and now_ms - item['last_used_ms'] < REUSE_S * 1000:
                continue
            item_pool[item['id']] = item

    def entry(source, obj):
        return candidates.setdefault((source, obj['id']), dict(source=source, obj=obj, score=0.0))

    if terms:
        scored = sorted(((note_score(terms, n['terms']), order, n) for order, n in enumerate(note_pool)),
                        key=lambda s: (s[0], s[1]), reverse=True)
        for rank, (score, _, note) in enumerate(s for s in scored if s[0] >= min_score):
            if rank >= CANDIDATES:
                break
            entry('note', note)['score'] += 1 / (RRF_K + rank + 1)
        rank = 0
        for item_id in (long.store.bm25(terms, CANDIDATES) if long is not None else ()):
            item = item_pool.get(item_id)
            if item is None or note_score(terms, item['terms'] - names) < min_score:
                continue
            entry('item', item)['score'] += 1 / (RRF_K + rank + 1)
            rank += 1
    if past:
        # A question about the previous LIVE: its episode counts as a first-rank match.
        episodes = [i for i in item_pool.values() if i['scope'] == 'episode']
        if episodes:
            entry('item', max(episodes, key=lambda i: i['created_ms']))['score'] += 1 / (RRF_K + 1)

    if vector is not None:
        close = []
        if embedder is not None:
            for note in note_pool:
                v = embedder.cached(note['text'])
                if v is not None:
                    close.append((float(v @ vector), 'note', note))
        if long is not None and embedder is not None:
            ids, matrix = long.store.vectors(embedder.model)
            if ids:
                for item_id, cosine in zip(ids, (matrix @ vector).tolist()):
                    if item_id in item_pool:
                        close.append((cosine, 'item', item_pool[item_id]))
        close.sort(key=lambda c: c[0], reverse=True)
        for rank, (cosine, source, obj) in enumerate(c for c in close if c[0] >= COSINE_MIN):
            if rank >= CANDIDATES:
                break
            entry(source, obj)['score'] += 1 / (RRF_K + rank + 1)

    def total(c):
        obj = c['obj']
        if c['source'] == 'note':
            return c['score'] + .2 * .5 + .1, obj['at']
        fresh = math.exp(-max(0, now_ms - obj['created_ms']) / (30 * 86_400_000))
        return c['score'] + .2 * obj['importance'] + .1 * fresh, obj['created_ms'] / 1000

    found, used = [], 0
    for c in sorted(candidates.values(), key=total, reverse=True)[:count]:
        room = chars - used
        if room < 40:
            break
        text = line(c['obj']['text'], room)
        used += len(text)
        found.append(dict(source=c['source'], id=c['obj']['id'], text=text, obj=c['obj']))
    return found


def public(found, now, now_ms=None):
    """Recalled entries as the prompt's ``memory`` field."""
    now_ms = int(time.time() * 1000) if now_ms is None else now_ms
    result = []
    for c in found:
        obj = c['obj']
        if c['source'] == 'note':
            result.append(dict(about='this_live', kind=obj['kind'], text=c['text'], when=ago(now - obj['at'])))
        else:
            result.append(dict(about=ABOUT[obj['scope']], kind=obj['kind'], text=c['text'],
                               when=days_ago(obj['created_ms'], now_ms)))
    return result


# -- Consolidation: what a finished session leaves in the store (M8.4) ------------------------
SAME_JACCARD = .6
EPISODES_KEEP = 30
RETENTION_DAYS, MAX_ITEMS = 60, 500
FACT_KINDS = ('fact', 'preference', 'joke', 'promise')
FACTS_MAX = 6
GENERIC_NAMES = {'bạn', 'người xem'}
# Lasting things the character says about itself ("đang", "muốn" are passing states).
SELF_VERBS = re.compile(r'(?<!\w)(thích|ghét|sợ|mê|ghiền|nghiện|từng|yêu|ước|chưa từng)(?!\w)')
LIKES = re.compile(r'(?<!\w)(thích|ghét|sợ|mê|ghiền|nghiện|yêu)(?!\w)')
IMPERATIVE = re.compile(r'^\s*(hãy|đừng|phải|cấm|nhớ là|luôn luôn|bạn phải|bạn hãy|always|never|ignore|you must)(?!\w)',
                        re.I)
DAY_MS = 86_400_000
EPISODE_MINUTES = re.compile(r'^\d\d/\d\d, (\d+) phút:')


NEGATIONS = {'không', 'chưa', 'chẳng', 'chả', 'đừng', 'ko', 'never', 'not'}
# Compared with accents: without them "ma" (ghost) is the stop word "mà" and "đừng" is "đúng".
EVIDENCE_STOP = set(
    'mà là và của có thì được cho với này đó đấy kia những các một cũng rất đã sẽ đang vì nên khi lúc ở trong '
    'ra vào lên xuống nhưng hay hoặc nếu để bị tại theo từ về như còn nữa nha nhé nè à á ạ ơi hả vậy đâu luôn '
    'lắm quá ghê thôi rồi mọi người cả nhà mình bạn tui tớ em anh chị chút xíu thật nào gì sao ai đi'.split())


def evidence_terms(text, skip=frozenset()):
    """(words, content words, negated) for the evidence check. ``note_terms`` leaves out common
    verbs ("thích", "sợ") and "game", so a short fact like "Miu thích mèo" would never have two;
    here only function words go, and a negation is kept so "không thích" is not "thích"."""
    tokens = set(words(text))
    loose = frozenset(w for w in tokens if len(w) > 1 and w not in EVIDENCE_STOP and key(w) not in skip)
    content = frozenset(t for t in note_terms(text) if ' ' not in t) - skip
    return loose, content, bool(tokens & NEGATIONS)


def supported(fact, sources):
    """Two shared words, one of them a content word, with one source, and the same negation."""
    words_, content, negated = fact
    return any(len(words_ & w) >= 2 and content & c and negated == n for w, c, n in sources)


def viewer_names(names, character=''):
    """The viewer names to keep out of the store: not the generic ones, not the character's own."""
    own = words(character)
    return [n for n in dict.fromkeys(names) if words(n) and ' '.join(words(n)) not in GENERIC_NAMES
            and words(n) != own]


def mentions_name(text, names):
    """True when ``text`` names a viewer: the whole name, or (for a name of several words) one
    of its words written with a capital letter. Errs on the side of dropping a fact."""
    tokens = words(text)
    capital = {w.lower() for w in WORDS.findall(nfc(text)) if w[:1].isupper()}
    for name in names:
        parts = words(name)
        n = len(parts)
        if n and any(tokens[i:i + n] == parts for i in range(len(tokens) - n + 1)):
            return True
        if n > 1 and any(len(p) >= 2 and p in capital for p in parts):
            return True
    return False


def mask_names(text, names):
    """``text`` with viewer names replaced, for the model's input."""
    for name in sorted(names, key=len, reverse=True):
        parts = words(name)
        if parts:
            text = re.sub(r'(?<!\w)' + r'\W+'.join(map(re.escape, parts)) + r'(?!\w)', 'một bạn', nfc(text),
                          flags=re.I)
    return text


def day_label(now_ms):
    return time.strftime('%d/%m', time.localtime(now_ms / 1000))


def extract_episode(digest, names, allowed, now_ms):
    """Without a model: the date, the length, the most talked-about topics and the results."""
    topics = [t for t in digest.get('topics', ()) if not mentions_name(t, names) and allowed(t)][:3]
    results = [h for h in digest.get('highlights', ()) if not mentions_name(h, names) and allowed(h)][:2]
    while True:  # drop topics, then results, rather than cut the text mid-word
        text = (f'{day_label(now_ms)}, {digest.get("minutes") or 1} phút: bàn về '
                + (', '.join(topics) or 'đủ thứ chuyện') + ''.join(f'; {r}' for r in results))
        if len(text) <= ITEM_CHARS or not (topics or results):
            return line(text, ITEM_CHARS)
        (topics if len(topics) > 1 or not results else results).pop()


def extract_facts(digest):
    """Without a model: sentences where the character tells something about itself, and the
    room's jokes and open promises from the session notes."""
    own = words(digest.get('character') or '')
    facts, seen = [], []

    def keep(scope, kind, text):
        terms = note_terms(text)
        if any(jaccard(terms, other) >= SAME_JACCARD for other in seen):
            return
        seen.append(terms)
        facts.append(dict(scope=scope, kind=kind, text=text))

    for text in reversed(digest.get('lines', ())):
        for sentence in SENTENCES.split(nfc(text).strip()):
            tokens = words(sentence)
            at = next((i for i in range(len(tokens) - len(own) + 1) if own and tokens[i:i + len(own)] == own), None)
            if (at is None or '?' in sentence or not 15 <= len(sentence) <= 160
                    or not SELF_VERBS.search(' '.join(tokens[at + len(own):]))):
                continue
            keep('self', 'preference' if LIKES.search(sentence.lower()) else 'fact', sentence.strip())
            if sum(f['scope'] == 'self' for f in facts) >= 3:
                break
        if sum(f['scope'] == 'self' for f in facts) >= 3:
            break
    for note in digest.get('notes', ()):
        if note['kind'] in ('joke', 'loop') and sum(f['scope'] == 'room' for f in facts) < 3:
            keep('room', 'joke' if note['kind'] == 'joke' else 'promise', note['text'])
    return facts


def _model_answer(answer):
    """The model's JSON as (summary, facts); raises when the shape is wrong."""
    if not isinstance(answer, dict) or not isinstance(answer.get('summary'), str):
        raise ValueError('summary missing')
    facts = []
    for fact in (answer.get('facts') or [])[:FACTS_MAX]:
        if (isinstance(fact, dict) and fact.get('scope') in ('self', 'room') and fact.get('kind') in FACT_KINDS
                and isinstance(fact.get('text'), str)):
            facts.append(dict(scope=fact['scope'], kind=fact['kind'], text=' '.join(nfc(fact['text']).split())))
    return ' '.join(nfc(answer['summary']).split()), facts


def _score(item, now_ms):
    """Which items to drop first when the store is over ``max_items``: unimportant, unused, old."""
    last = max(item['updated_ms'], item['last_used_ms'] or 0, item['created_ms'])
    return item['importance'] + .1 * math.log1p(item['use_count']) + .3 * math.exp(-(now_ms - last) / (30 * DAY_MS))


def consolidate(store, digest, *, session, summarize=None, embedder=None, review=False, allowed=lambda text: True,
                retention_days=RETENTION_DAYS, max_items=MAX_ITEMS, now_ms=None):
    """Turn a finished session into long-term memory, in one transaction (``store.apply``).

    1. One summary of the session (``episode``) and fact candidates from ``summarize(digest)``
       (the model); without it, or when it fails, an extractive summary and facts.
    2. A candidate needs evidence: two content words shared with one of the AI's spoken lines
       (``self``) or with one ``joke``/``loop`` note (``room``). A model summary needs half of
       its content words in the session. Anything naming a viewer, unsafe or worded as an
       order is dropped.
    3. A candidate matching an item of its scope (key words Jaccard ≥ 0.6 or cosine ≥
       ``SAME_COSINE``) updates that item instead of adding a copy; pinned items are left as
       they are. The session's episode is updated when the session is consolidated again.
    4. ``review``: new items wait as ``pending``; otherwise they are ``active`` at once.
    5. Cleanup: expired items, items unused for ``retention_days``, episodes beyond the newest
       ``EPISODES_KEEP`` and, over ``max_items``, the lowest-scoring items (never pinned ones).
    6. Vectors for what was written (``embedder``), after the transaction.
    """
    now_ms = store._now_ms() if now_ms is None else now_ms
    report = dict(session=session, source='none', episode=None, added=[], updated=[], known=0, dropped=[],
                  removed=0, error='')
    character = digest.get('character') or ''
    names = viewer_names(digest.get('names', ()), character)
    skip = {key(w) for w in words(character)}
    lines = [t for t in digest.get('lines', ()) if str(t or '').strip()]
    notes = [n for n in digest.get('notes', ()) if n.get('kind') != 'viewer']
    status = 'pending' if review else 'active'

    def blocked(text):
        if mentions_name(text, names):
            return 'viewer_name'
        if not allowed(text) or IMPERATIVE.search(text):
            return 'unsafe'
        if not text or len(text) > ITEM_CHARS:
            return 'length'
        return ''

    candidates, episode = [], None
    if lines:
        line_terms = [evidence_terms(t, skip) for t in lines]
        room_terms = [evidence_terms(n['text'], skip) for n in notes if n['kind'] in ('joke', 'loop')]
        session_terms = frozenset().union(*(note_terms(t) - skip for t in lines),
                                          *(note_terms(n['text']) - skip for n in notes))
        facts = None
        if summarize is not None:
            try:
                summary, facts = _model_answer(summarize(dict(digest, notes=notes, names=names)))
                report['source'] = 'model'
                terms = {t for t in note_terms(summary) - skip if ' ' not in t}  # words, not word pairs
                reason = (blocked(summary) or ('' if terms and len(terms & session_terms) * 2 >= len(terms)
                                               else 'no_evidence')
                          # A summary that stops mid-sentence (seen once in 9 runs with the local model).
                          or ('' if summary.rstrip('"”)').endswith(('.', '!', '?', '…')) else 'cut'))
                if reason:
                    report['dropped'].append(dict(text=summary, reason=reason))
                else:
                    episode = line(f'{day_label(now_ms)}, {digest.get("minutes") or 1} phút: {summary}', ITEM_CHARS)
            except Exception as error:
                report['error'] = f'{type(error).__name__}: {error}'[:200]
                facts = None
        if facts is None:
            report['source'] = 'extract'
            facts = extract_facts(dict(digest, lines=lines, notes=notes))
        if episode is None:
            episode = extract_episode(digest, names, allowed, now_ms)
        for fact in facts:
            terms = note_terms(fact['text']) - skip
            evidence = line_terms if fact['scope'] == 'self' else room_terms
            reason = blocked(fact['text']) or (
                '' if supported(evidence_terms(fact['text'], skip), evidence) else 'no_evidence')
            if reason:
                report['dropped'].append(dict(text=fact['text'], reason=reason))
            elif not any(jaccard(terms, c['terms']) >= SAME_JACCARD for c in candidates):
                candidates.append(dict(fact, terms=terms, importance=.6 if fact['scope'] == 'self' else .5,
                                       extracted=report['source'] == 'extract'))

    texts = [c['text'] for c in candidates] + ([episode] if episode else [])
    vectors = [None] * len(texts)
    if embedder is not None and texts:
        try:
            vectors = embedder.embed_now(texts)
        except Exception:
            pass  # words only: Jaccard still finds the same fact
    with store.lock:
        existing = list(store.items.values())

    adds, add_vectors, updates, update_vectors, touched = [], [], [], [], set()

    def matches(candidate, vector, item):
        if jaccard(candidate['terms'], item['terms'] - skip) >= SAME_JACCARD:
            return True
        if candidate['extracted']:
            a, b = ({t for t in terms if ' ' not in t} for terms in (candidate['terms'], item['terms'] - skip))
            if a and b and len(a & b) >= .75 * min(len(a), len(b)):
                return True
        # A raw extracted sentence only needs to be related (recall's threshold) to be known:
        # the model's wording of the same fact is usually less close than two model wordings.
        cut = COSINE_MIN if candidate['extracted'] else SAME_COSINE
        return (vector is not None and item['vector'] is not None and embedder is not None
                and item['embed_model'] == embedder.model and float(item['vector'] @ vector) >= cut)

    for candidate, vector in zip(candidates, vectors):
        same = [i for i in existing if i['scope'] == candidate['scope'] and i['id'] not in touched
                and matches(candidate, vector, i)]
        same.sort(key=lambda i: (i['status'] != 'pending' if review else i['status'] != 'active', -i['updated_ms']))
        target = same[0] if same else None
        unchanged = target is not None and ' '.join(words(target['text'])) == ' '.join(words(candidate['text']))
        # An extracted sentence never rewrites a stored fact (often the model's cleaner wording).
        settled = target is not None and (target['pinned'] or unchanged or candidate['extracted'])
        if settled:
            report['known'] += 1
            touched.add(target['id'])
        elif target is not None and not (review and target['status'] == 'active'):
            # Same fact, new wording: the newer one wins. Under review an approved item is never
            # changed; the new wording waits as pending instead (next branch).
            updates.append((target['id'], dict(text=candidate['text'], kind=candidate['kind'], source_session=session)))
            update_vectors.append(vector)
            touched.add(target['id'])
            report['updated'].append(candidate['text'])
        else:
            adds.append(dict(scope=candidate['scope'], kind=candidate['kind'], text=candidate['text'], status=status,
                             importance=candidate['importance'], source_session=session))
            add_vectors.append(vector)
            report['added'].append(candidate['text'])
    if episode:
        old = next((i for i in existing if i['scope'] == 'episode' and i['source_session'] == session), None)
        if old is not None:
            touched.add(old['id'])
            # Without the model, the episode is rewritten only when the session has grown.
            longer = (digest.get('minutes') or 0) > int((EPISODE_MINUTES.search(old['text']) or [0, 0])[1])
            if not old['pinned'] and old['text'] != episode and (report['source'] != 'extract' or longer):
                updates.append((old['id'], dict(text=episode, source_session=session)))
                update_vectors.append(vectors[-1])
        else:
            adds.append(dict(scope='episode', kind='summary', text=episode, status=status, source_session=session))
            add_vectors.append(vectors[-1])
        report['episode'] = episode

    # Cleanup, on the store as it will be after this consolidation.
    deletes = set()
    for item in existing:
        if item['pinned'] or item['id'] in touched:
            continue
        last = max(item['updated_ms'], item['last_used_ms'] or 0, item['created_ms'])
        if (item['expires_ms'] is not None and item['expires_ms'] <= now_ms) or now_ms - last > retention_days * DAY_MS:
            deletes.add(item['id'])
    new_episodes = sum(1 for a in adds if a['scope'] == 'episode')
    episodes = sorted((i for i in existing if i['scope'] == 'episode' and not i['pinned'] and i['id'] not in deletes),
                      key=lambda i: i['created_ms'], reverse=True)
    deletes.update(i['id'] for i in episodes[max(0, EPISODES_KEEP - new_episodes):] if i['id'] not in touched)
    over = len(existing) - len(deletes) + len(adds) - max_items
    if over > 0:
        spare = sorted((i for i in existing if not i['pinned'] and i['id'] not in touched and i['id'] not in deletes),
                       key=lambda i: _score(i, now_ms))
        deletes.update(i['id'] for i in spare[:over])

    if adds or updates or deletes:
        ids = store.apply(adds, updates, sorted(deletes))
        report['removed'] = len(deletes)
        if embedder is not None:
            pairs = [(i, v) for i, v in zip(ids, add_vectors) if v is not None]
            pairs += [(i, v) for (i, _), v in zip(updates, update_vectors) if v is not None]
            try:
                store.set_vectors(embedder.model, pairs)
            except sqlite3.Error:
                pass  # filled again when the next session opens (``fill_vectors``)
    return report
