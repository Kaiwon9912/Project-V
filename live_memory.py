"""Session memory of what the AI has said, used only to avoid repeating itself (M8.1).

``live_context.LiveContextWindow`` keeps the few pairs the model sees. ``SpokenLedger`` keeps
every line the AI spoke in this session and ``RepeatGuard`` derives short "avoid" lists from
it. The ledger is never sent to the model whole.

Four checks (thresholds in ``RepeatGuard.DEFAULTS``):
- a closing question similar to one already asked (20 minutes; the whole session for the
  same viewer) is listed in ``already_asked`` and cut from the spoken line;
- an interjection, opener or ending used ``phrase_limit`` times in the last ``phrase_window``
  lines is listed in ``avoid_phrases``; a banned interjection opener is cut from the line;
- a topic (two adjacent content words) in ``topic_limit`` of the last ``topic_window`` lines,
  or ``topic_burst`` times in 10 minutes, rests for ``topic_rest_min`` minutes
  (``saturated_topics``). A topic the viewer brought up is not counted;
- a line nearly identical to a recent one is reported by ``duplicate_of``.

M8.2 adds ``SessionNotes`` (pairs that fell out of the four-pair window, as short lines that
come back into the prompt only when the current comment is about them) and ``MemoryJournal``
(the ledger and notes on disk, so a restart in the same channel still remembers).

Everything here is plain string work: no model call on the reply path.
"""
from collections import Counter, deque
import copy
import hashlib
import json
from pathlib import Path
import re
import sqlite3
from threading import RLock
import time
import unicodedata

from conversation import normalized, STOP
from live_context import ago, ends_with_question, line, strip_closing_question

GUARDED = ('comment', 'idle')  # lines the model wrote; greetings, thanks and game lines are templates
SENTENCES = re.compile(r'(?<=[.!?…])\s+')
WORDS = re.compile(r'[^\W_]+')
LEADING_PUNCT = re.compile(r'^[\s,!.…~\-–—:;]+')
VOCATIVE = re.compile(r'^\s*[,!…~]')

# Left out when comparing questions: particles and the ways of addressing the room vary freely.
PARTICLES = set('a ah ha ho nhi nha nhe ne vay day chua ko k khong oi con thi roi luon moi nguoi ca '
                'cac tui ta'.split())
# Words too common in streamer talk to count as a topic (compared without accents).
FILLER = set(normalized(w).replace('đ', 'd') for w in (
    'mọi người cả nhà mình bạn các chúng ta tụi hôm nay qua rồi luôn vậy đấy đây hả ui ơi ôi thật '
    'cũng còn chứ thôi làm vui nhé nhỉ ấy kia nữa đi đâu được rất hơn nhất nhiều ít biết thấy muốn '
    'nghe xem ai tất chắc hen em anh chị cậu giờ lúc khi nếu vì nên từ đến sau lên xuống ra vào thêm '
    'ngày đúng oke ok haha hihi hehe hì trời thích kể chuyện câu vâng dạ ừ à á ạ quá lắm nè nha '
    'chơi game live stream tiktok follow chat bình luận cảm ơn chào xin ý nghĩ thì là mà như vẫn '
    'đang sẽ đã có không một hai ba cái con người nào kiểu thế này đó gì sao lại nói hỏi').split())


def nfc(text):
    return unicodedata.normalize('NFC', str(text or ''))


def words(text):
    return WORDS.findall(nfc(text).lower())


def key(word):
    return normalized(word).replace('đ', 'd')


def closing_question(text):
    sentences = [part for part in SENTENCES.split(nfc(text).strip()) if part]
    return sentences[-1] if sentences and ends_with_question(sentences[-1]) else ''


def question_terms(text):
    return {key(w) for w in words(text) if len(w) > 1 and key(w) not in STOP and key(w) not in PARTICLES}


def viewer_key(user):
    """Viewer IDs are kept only as a short one-way key, so nothing on disk names a TikTok account."""
    return hashlib.sha256(f'live-memory|{user}'.encode()).hexdigest()[:16]


def jaccard(a, b):
    return len(a & b) / len(a | b) if a and b else 0.0


def shingles(text):
    keys = [key(w) for w in words(text)]
    if len(keys) < 5:
        return {' '.join(keys)} if keys else set()
    return {' '.join(keys[i:i + 3]) for i in range(len(keys) - 2)}


def topics(text, skip=()):
    """Topic keys (two adjacent content words, or a number) → the content run they belong to."""
    found, run = {}, []

    def close():
        if not run:
            return
        display = ' '.join(word for word, _ in run)
        for (_, a), (_, b) in zip(run, run[1:]):
            found[f'{a} {b}'] = display
        run.clear()

    for word in words(text):
        k = key(word)
        if any(c.isdigit() for c in k):
            close()
            if len(k) >= 3:
                found[k] = word
            continue
        if len(k) > 1 and k not in FILLER and k not in STOP and k not in skip:
            run.append((word, k))
        else:
            close()
    close()
    return found


class SpokenLedger:
    """Every line the AI spoke this session, newest last. Entries are never changed after adding."""
    LIMIT = 300

    def __init__(self, limit=LIMIT):
        self.entries = deque(maxlen=limit)

    def add(self, entry):
        self.entries.append(entry)

    def guarded(self):
        return [e for e in self.entries if e['kind'] in GUARDED]

    def clear(self):
        self.entries.clear()

    def __len__(self):
        return len(self.entries)


class RepeatGuard:
    DEFAULTS = dict(question_cooldown_min=20, question_similarity=.6, question_cosine=.82,
                    phrase_limit=2, phrase_window=10,
                    topic_limit=3, topic_window=6, topic_burst=6, topic_burst_min=10, topic_rest_min=5,
                    duplicate_similarity=.7, duplicate_window=50)
    ASKED_LIMIT = 6
    PHRASE_LIMIT = 12
    TOPIC_LIMIT = 5

    def __init__(self, clock=time.monotonic, interjections=(), **settings):
        self.clock = clock
        self.embedder = None  # long_memory.Embedder (M8.3): also catches questions reworded
        self.ledger = SpokenLedger()
        self.settings = dict(self.DEFAULTS)
        self.configure(**settings)
        self.set_interjections(interjections)
        self.clear()

    def __deepcopy__(self, memo):
        # Ledger entries are immutable: a preview copy shares them and copies only the containers.
        clone = copy.copy(self)
        clone.ledger = SpokenLedger()
        clone.ledger.entries = deque(self.ledger.entries, maxlen=self.ledger.entries.maxlen)
        clone.settings = dict(self.settings)
        clone.resting = {k: dict(v) for k, v in self.resting.items()}
        clone.counted_since = dict(self.counted_since)
        clone.forgotten = dict(self.forgotten)
        return clone

    def configure(self, **values):
        for name, value in values.items():
            if name in self.DEFAULTS and value is not None:
                self.settings[name] = type(self.DEFAULTS[name])(value)

    def set_interjections(self, phrases):
        items = sorted({nfc(p).lower().strip() for p in phrases if str(p).strip()}, key=len, reverse=True)
        self.interjections = set(items)
        # Very short ones ("à", "ơ", "ui") only count at the start of a line.
        anywhere = [p for p in items if len(p) > 2]
        self.pattern = re.compile(r'(?<!\w)(' + '|'.join(map(re.escape, anywhere)) + r')(?!\w)') if anywhere else None

    def clear(self):
        self.ledger.clear()
        self.resting = {}        # topic key → dict(display, until)
        self.counted_since = {}  # topic key → time; older mentions no longer count
        self.forgotten = {}      # ('question'|'phrase', value) → time; earlier lines ignored

    # -- writes ------------------------------------------------------------------------------
    def phrases(self, text):
        low = nfc(text).lower().strip()
        tokens = words(low)
        found = set()
        if self.pattern is not None:
            found.update(m.group(1) for m in self.pattern.finditer(low))
        start = next((p for p in sorted(self.interjections, key=len, reverse=True)
                      if low.startswith(p) and (len(low) == len(p) or not low[len(p)].isalnum())), None)
        if start:
            found.add(start)
        if len(tokens) >= 3:
            found.add(' '.join(tokens[:2]))
        if len(tokens) >= 4:
            found.add(' '.join(tokens[-2:]))
        return found

    def record(self, kind, text, *, users=(), names=(), prompt='', at=None):
        """Add a spoken line. ``prompt`` is what the viewers said: its topics do not count."""
        text = nfc(text).strip()
        if not text:
            return None
        now = self.clock() if at is None else at
        skip = {key(w) for name in names for w in words(name)}
        brought_up = set(topics(prompt, skip))
        entry = self._entry(kind, text, tuple(viewer_key(u) for u in users),
                            {k: v for k, v in topics(text, skip).items() if k not in brought_up}, now)
        self._add(entry)
        return entry

    def _entry(self, kind, text, users, topic_map, at):
        question = closing_question(text)
        return dict(at=at, kind=kind, text=text, users=tuple(users), question=question,
                    qterms=question_terms(question), phrases=frozenset(self.phrases(text)),
                    topics=dict(topic_map), shingles=frozenset(shingles(text)))

    def _add(self, entry):
        self.ledger.add(entry)
        if entry['kind'] in GUARDED:
            self._update_topics(entry, entry['at'])
            if entry['question'] and self.embedder is not None:
                self.embedder.prefetch(entry['question'], background=True)

    def restore(self, rows, now=None):
        """Replace the ledger with saved lines (oldest first; see ``MemoryJournal.load``).

        Topic rests are rebuilt by replaying the lines in order, so a topic that was resting
        before a restart is still resting afterwards. Operator "forget" marks are not saved.
        """
        now = self.clock() if now is None else now
        self.clear()
        for row in rows:
            text = nfc(row.get('text')).strip()
            if text:
                self._add(self._entry(row['kind'], text, tuple(row.get('users') or ()),
                                      row.get('topics') or {}, now - max(0.0, float(row['age_s']))))

    def _update_topics(self, entry, now):
        s = self.settings
        lines = self.ledger.guarded()
        window = lines[-s['topic_window']:]
        burst = [e for e in lines if now - e['at'] <= s['topic_burst_min'] * 60]
        for k, display in entry['topics'].items():
            since = self.counted_since.get(k, float('-inf'))
            recent = sum(1 for e in window if k in e['topics'] and e['at'] > since)
            total = sum(1 for e in burst if k in e['topics'] and e['at'] > since)
            if recent >= s['topic_limit'] or total >= s['topic_burst']:
                self.resting[k] = dict(display=display, until=now + s['topic_rest_min'] * 60)
                self.counted_since[k] = now

    # -- reads -------------------------------------------------------------------------------
    def _similar_question(self, a_text, a_terms, entry, a_vector=None):
        if len(a_terms) < 2 or len(entry['qterms']) < 2:
            same = ' '.join(key(w) for w in words(a_text)) == ' '.join(key(w) for w in words(entry['question']))
        else:
            same = jaccard(a_terms, entry['qterms']) >= self.settings['question_similarity']
        if same or a_vector is None:
            return same
        # Reworded with other words (M8.3): only questions whose vector is ready count.
        vector = self.embedder.cached(entry['question'])
        return vector is not None and float(vector @ a_vector) >= self.settings['question_cosine']

    def question_vector(self, text):
        """The closing question's vector, waiting at most the embedder deadline (None: words only)."""
        question = closing_question(text)
        return self.embedder.settle(question) if question and self.embedder is not None else None

    def _asked(self, users=(), now=None):
        now = self.clock() if now is None else now
        cooldown = self.settings['question_cooldown_min'] * 60
        users = {viewer_key(u) for u in users}
        for entry in self.ledger.guarded():
            if not entry['question']:
                continue
            if entry['at'] <= self.forgotten.get(('question', self._qkey(entry['question'])), float('-inf')):
                continue
            if now - entry['at'] <= cooldown or users & set(entry['users']):
                yield entry

    @staticmethod
    def _qkey(question):
        return ' '.join(key(w) for w in words(question))

    def repeated_question(self, text, users=(), now=None):
        """The earlier question that the closing question of ``text`` repeats, or ''."""
        question = closing_question(text)
        if not question:
            return ''
        terms = question_terms(question)
        vector = self.question_vector(question)
        for entry in self._asked(users, now):
            if self._similar_question(question, terms, entry, vector):
                return entry['question']
        return ''

    def asked_list(self, query='', users=(), now=None, count=ASKED_LIMIT):
        """Questions that must not be asked again, the ones closest to ``query`` first."""
        terms = question_terms(query)
        seen, items = set(), []
        for order, entry in enumerate(self._asked(users, now)):
            k = self._qkey(entry['question'])
            if k in seen:
                continue
            seen.add(k)
            items.append((jaccard(terms, entry['qterms']), order, entry['question']))
        items.sort(key=lambda item: (item[0], item[1]), reverse=True)
        return [line(text, 100) for _, _, text in items[:count]]

    def phrase_counts(self):
        s = self.settings
        counts = Counter()
        for entry in self.ledger.guarded()[-s['phrase_window']:]:
            for phrase in entry['phrases']:
                if entry['at'] > self.forgotten.get(('phrase', phrase), float('-inf')):
                    counts[phrase] += 1
        return counts

    def banned_phrases(self):
        limit = self.settings['phrase_limit']
        return [p for p, c in self.phrase_counts().most_common() if c >= limit]

    def avoid_phrases(self):
        """Banned phrases first, then the openers of the last three lines."""
        result = list(self.banned_phrases())
        for entry in reversed(self.ledger.guarded()[-3:]):
            tokens = words(entry['text'])
            if len(tokens) >= 3:
                opener = ' '.join(tokens[:2])
                if opener not in result:
                    result.append(opener)
        return result[:self.PHRASE_LIMIT]

    def saturated(self, now=None, prompt=''):
        """Resting topics, minus the ones the current comments bring up themselves."""
        now = self.clock() if now is None else now
        brought_up = set(topics(prompt))
        shown = []
        for k, rest in self.resting.items():
            if rest['until'] > now and k not in brought_up and rest['display'] not in shown:
                shown.append(rest['display'])
        return shown[:self.TOPIC_LIMIT]

    def touches_resting(self, text, now=None):
        now = self.clock() if now is None else now
        return any(self.resting.get(k, {}).get('until', 0) > now for k in topics(text))

    def duplicate_of(self, text):
        """A recent line that ``text`` nearly repeats, or ''."""
        mine = shingles(text)
        if not mine:
            return ''
        s = self.settings
        for entry in reversed(self.ledger.guarded()[-s['duplicate_window']:]):
            if jaccard(mine, entry['shingles']) >= s['duplicate_similarity']:
                return entry['text']
        return ''

    # -- shaping a new line ------------------------------------------------------------------
    def _strip_opener(self, text, banned):
        low = text.lower()
        for phrase in sorted(banned, key=len, reverse=True):
            if not low.startswith(phrase) or (len(low) > len(phrase) and low[len(phrase)].isalnum()):
                continue
            rest = text[len(phrase):]
            if phrase not in self.interjections and not VOCATIVE.match(rest):
                continue  # an ordinary opener ("Câu này") cannot be cut without breaking the sentence
            rest = LEADING_PUNCT.sub('', rest)
            if len(words(rest)) < 3:
                return text
            return rest[0].upper() + rest[1:]
        return text

    def polish(self, text, users=(), now=None):
        """Cut a repeated closing question and a banned interjection opener. Returns (text, flags)."""
        text = nfc(text).strip()
        flags = dict(question_cut=False, phrase_cut=0)
        if self.repeated_question(text, users, now):
            stripped = strip_closing_question(text)
            if stripped != text:
                text, flags['question_cut'] = stripped, True
        banned = set(self.banned_phrases())
        for _ in range(2):
            cut = self._strip_opener(text, banned)
            if cut == text:
                break
            text = cut
            flags['phrase_cut'] += 1
        return text, flags

    # -- operator ----------------------------------------------------------------------------
    def forget(self, kind, value):
        """Let one question, phrase or topic be used again."""
        now = self.clock()
        if kind == 'topic':
            keys = [k for k, rest in self.resting.items() if rest['display'] == value]
            for k in keys:
                self.resting.pop(k)
                self.counted_since[k] = now
            return bool(keys)
        if kind == 'question':
            self.forgotten[('question', self._qkey(value))] = now
            return True
        if kind == 'phrase':
            self.forgotten[('phrase', nfc(value).lower())] = now
            return True
        return False

    def snapshot(self, now=None):
        now = self.clock() if now is None else now
        cooldown = self.settings['question_cooldown_min'] * 60
        asked, seen = [], set()
        for entry in reversed(list(self._asked((), now))):
            k = self._qkey(entry['question'])
            if k not in seen:
                seen.add(k)
                asked.append(dict(text=entry['question'], age_s=round(now - entry['at']),
                                  left_s=max(0, round(cooldown - (now - entry['at'])))))
        limit = self.settings['phrase_limit']
        phrases = [dict(text=p, count=c, banned=c >= limit) for p, c in self.phrase_counts().most_common(15)]
        resting, shown = [], set()
        for rest in self.resting.values():
            if rest['until'] > now and rest['display'] not in shown:
                shown.add(rest['display'])
                resting.append(dict(text=rest['display'], left_s=round(rest['until'] - now)))
        # Topics of the last ten lines (Memory tab): how often each came up, before it rests.
        counts, display = Counter(), {}
        for entry in self.ledger.guarded()[-10:]:
            for k, shown in entry['topics'].items():
                counts[k] += 1
                display.setdefault(k, shown)
        mentions, seen = [], set()
        for k, count in counts.most_common():
            if count < 2 or len(mentions) == 8:
                break
            if display[k] not in seen:
                seen.add(display[k])
                mentions.append(dict(text=display[k], count=count, resting=display[k] in shown))
        return dict(lines=len(self.ledger), asked=asked[:20], phrases=phrases, topics=resting, mentions=mentions)


# -- Tier 2: session notes (M8.2) -------------------------------------------------------------
NOTE_KINDS = ('said', 'viewer', 'loop', 'joke')
NOTE_CHARS = 160


def note_terms(text):
    """Content words and two-word topics of a note, compared without accents."""
    singles = {k for k in (key(w) for w in words(text))
               if len(k) > 1 and k not in STOP and k not in FILLER and k not in PARTICLES}
    return frozenset(singles | set(topics(text)))


def note_score(a, b):
    """Shared content: a shared two-word topic counts double."""
    return sum(2 if ' ' in term else 1 for term in a & b)


def pair_line(pair):
    """Step 1 of a note, without a model: who asked what, and the first sentence of the answer."""
    viewers = [v for v in pair.get('viewers') or () if v]
    who = ', '.join(viewers[:2]) + (f' và {len(viewers) - 2} bạn' if len(viewers) > 2 else '')
    question = line(' / '.join(pair['questions']), 60)
    answer = line(next((s for s in SENTENCES.split(pair['answer'].strip()) if s), ''), 80)
    return f'{who or "Người xem"}: "{question}" → đã đáp: "{answer}"'


class SessionNotes:
    """What was talked about earlier in this session, after it left the four-pair window.

    A pair that falls out of the window becomes a raw ``said`` line at once. While the room
    is quiet a background model call may fold up to ``MERGE_MAX`` raw lines into at most
    three typed notes (``said``, ``viewer``, ``loop``, ``joke``); if it fails the raw lines
    stay. Notes reach the prompt only through ``relevant``: those sharing content with the
    current comment, never one offered in the last 10 minutes or 3 lines.
    """
    LIMIT = 60
    MERGE_MIN, MERGE_MAX = 4, 8
    RECALL_LIMIT, RECALL_CHARS = 2, 300
    REUSE_S, REUSE_TURNS = 600, 3
    MIN_SCORE = 2

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.epoch = 0
        self.stats = dict(merged=0, failed=0, aborted=0)
        self.clear()

    def clear(self):
        self.items = []
        self.next_id = 1
        self.turn = 0
        self.epoch += 1  # a merge started before this no longer applies

    def _new(self, kind, text, at, raw):
        note = dict(id=self.next_id, at=at, kind=kind, text=text, raw=raw, terms=note_terms(text),
                    used_at=None, used_turn=None, merge_failed=False)
        self.next_id += 1
        return note

    def _trim(self):
        while len(self.items) > self.LIMIT:
            self.items.remove(next((n for n in self.items if n['raw']), self.items[0]))

    def add_pair(self, pair):
        text = pair_line(pair)
        note = self._new('said', text, pair['at'], raw=True)
        self.items.append(note)
        self._trim()
        return note

    def restore(self, rows, now=None):
        now = self.clock() if now is None else now
        self.clear()
        for row in rows:
            if row.get('kind') in NOTE_KINDS and str(row.get('text') or '').strip():
                self.items.append(self._new(row['kind'], line(nfc(row['text']).strip(), 240),
                                            now - max(0.0, float(row['age_s'])), bool(row.get('raw'))))
        self._trim()

    def forget(self, note_id):
        before = len(self.items)
        self.items = [n for n in self.items if n['id'] != note_id]
        return len(self.items) != before

    # -- recall ------------------------------------------------------------------------------
    def relevant(self, query, now=None, count=RECALL_LIMIT, chars=RECALL_CHARS, skip=()):
        """Notes about what ``query`` is about, best first, at most ``chars`` characters in all.
        ``skip``: names (the character's) that are in almost every line and prove nothing."""
        now = self.clock() if now is None else now
        terms = note_terms(query) - {key(w) for name in skip for w in words(name)}
        if not terms or count <= 0:
            return []
        scored = []
        for order, note in enumerate(self.items):
            if note['used_at'] is not None and (now - note['used_at'] < self.REUSE_S
                                                or self.turn - note['used_turn'] <= self.REUSE_TURNS):
                continue
            score = note_score(terms, note['terms'])
            if score >= self.MIN_SCORE:
                scored.append((score, order, note))
        scored.sort(key=lambda item: (item[0], item[1]), reverse=True)
        found, total = [], 0
        for _, _, note in scored[:count]:
            room = chars - total
            if room < 40:
                break
            text = line(note['text'], room)
            total += len(text)
            found.append(dict(note, text=text))
        return found

    def mark_used(self, ids, now=None):
        now = self.clock() if now is None else now
        for note in self.items:
            if note['id'] in ids:
                note['used_at'], note['used_turn'] = now, self.turn

    # -- background merge ----------------------------------------------------------------------
    def merge_job(self):
        raw = [n for n in self.items if n['raw'] and not n['merge_failed']]
        if len(raw) < self.MERGE_MIN:
            return None
        batch = raw[:self.MERGE_MAX]
        return dict(epoch=self.epoch, ids=[n['id'] for n in batch], lines=[n['text'] for n in batch])

    def apply_merge(self, job, merged, allowed=lambda text: True, skip=()):
        """Replace the job's raw lines with model notes. False (raw lines kept) when the job is
        stale or no note is usable: wrong kind, unsafe, or not backed by the raw lines (fewer
        than two shared words, not counting the ``skip`` names)."""
        if job['epoch'] != self.epoch:
            return False
        batch = [n for n in self.items if n['id'] in job['ids'] and n['raw']]
        if len(batch) != len(job['ids']):
            return False
        names = {key(w) for name in skip for w in words(name)}
        evidence = frozenset().union(*(n['terms'] for n in batch)) - names
        notes = []
        for item in (merged or [])[:3]:
            if not isinstance(item, dict):
                continue
            kind, text = item.get('kind'), ' '.join(nfc(item.get('text')).split())
            if (kind not in NOTE_KINDS or not text or len(text) > NOTE_CHARS or not allowed(text)
                    or note_score(note_terms(text), evidence) < self.MIN_SCORE):
                continue
            notes.append((kind, text))
        if not notes:
            self.merge_failed(job)
            return False
        at = max(n['at'] for n in batch)
        position = self.items.index(batch[0])
        self.items = [n for n in self.items if n not in batch]
        self.items[position:position] = [self._new(kind, text, at, raw=False) for kind, text in notes]
        self.stats['merged'] += 1
        return True

    def merge_failed(self, job, aborted=False):
        """The model failed or was too slow: keep the raw lines and do not try them again.
        ``aborted`` (a viewer started waiting) counts but lets the lines be tried later."""
        if aborted:
            self.stats['aborted'] += 1
            return
        self.stats['failed'] += 1
        if job['epoch'] == self.epoch:
            for note in self.items:
                if note['id'] in job['ids']:
                    note['merge_failed'] = True

    def snapshot(self, now=None):
        now = self.clock() if now is None else now
        return dict(items=[dict(id=n['id'], kind=n['kind'], text=n['text'], raw=n['raw'],
                                age_s=round(now - n['at']), used=n['used_at'] is not None)
                           for n in self.items],
                    raw=sum(1 for n in self.items if n['raw']), **self.stats)

    def public(self, notes, now=None):
        """Recalled notes as the prompt's ``memory`` field."""
        now = self.clock() if now is None else now
        return [dict(about='this_live', kind=n['kind'], text=n['text'], when=ago(now - n['at'])) for n in notes]


# -- On disk: the session's short-term memory (M8.2) -----------------------------------------
class MemoryJournal:
    """``data/live-memory.sqlite3``: the spoken ledger and session notes of each channel.

    A channel is the TikTok account. Its rows are deleted ``RESUME_GAP_S`` after its last line,
    so a restart or reconnect within that gap continues the session and nothing outlives it.
    Viewer IDs are stored only as ``viewer_key`` hashes; deleted rows are zeroed on disk.
    M8.3 adds the long-term tables to the same file.
    """
    RESUME_GAP_S = 2 * 3600
    LEDGER_LIMIT = SpokenLedger.LIMIT

    def __init__(self, path, wall=time.time):
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        self.wall = wall
        self.lock = RLock()
        self.error = ''
        self.db = sqlite3.connect(path, timeout=.05, check_same_thread=False)
        try:
            self.db.executescript("""
                PRAGMA journal_mode=WAL;
                PRAGMA synchronous=NORMAL;
                PRAGMA secure_delete=ON;
                CREATE TABLE IF NOT EXISTS channels (channel TEXT PRIMARY KEY, last_ms INTEGER NOT NULL);
                CREATE TABLE IF NOT EXISTS spoken_ledger (
                    id INTEGER PRIMARY KEY, channel TEXT NOT NULL, at_ms INTEGER NOT NULL,
                    kind TEXT NOT NULL, text TEXT NOT NULL, meta_json TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS spoken_ledger_channel ON spoken_ledger(channel, id);
                CREATE TABLE IF NOT EXISTS session_notes (
                    channel TEXT NOT NULL, position INTEGER NOT NULL, at_ms INTEGER NOT NULL,
                    kind TEXT NOT NULL, text TEXT NOT NULL, raw INTEGER NOT NULL,
                    PRIMARY KEY(channel, position)
                );
                CREATE TABLE IF NOT EXISTS session_names (
                    channel TEXT NOT NULL, name TEXT NOT NULL, PRIMARY KEY(channel, name)
                );
            """)
            with self.lock, self.db:
                # M8.4: when the session began, so a resumed session keeps one episode.
                if 'started_ms' not in {row[1] for row in self.db.execute('PRAGMA table_info(channels)')}:
                    self.db.execute('ALTER TABLE channels ADD COLUMN started_ms INTEGER')
                self._purge()
        except Exception:
            self.db.close()
            raise

    def _now_ms(self):
        return int(self.wall() * 1000)

    def _purge(self):
        cutoff = self._now_ms() - self.RESUME_GAP_S * 1000
        old = [row[0] for row in self.db.execute('SELECT channel FROM channels WHERE last_ms < ?', (cutoff,))]
        for channel in old:
            self._delete(channel)

    def _delete(self, channel):
        for table in ('spoken_ledger', 'session_notes', 'session_names', 'channels'):
            self.db.execute(f'DELETE FROM {table} WHERE channel = ?', (channel,))

    def _touch(self, channel):
        now = self._now_ms()
        self.db.execute('INSERT INTO channels(channel, last_ms, started_ms) VALUES(?, ?, ?) '
                        'ON CONFLICT(channel) DO UPDATE SET last_ms = excluded.last_ms', (channel, now, now))

    def begin(self, channel):
        """When this channel's session began (ms): now for a new session, the first start for a
        resumed one. Called after ``load``, which has dropped a session older than the gap."""
        now = self._now_ms()
        with self.lock, self.db:
            self.db.execute('INSERT INTO channels(channel, last_ms, started_ms) VALUES(?, ?, ?) ON CONFLICT(channel) '
                            'DO UPDATE SET started_ms = COALESCE(channels.started_ms, excluded.started_ms)',
                            (channel, now, now))
            return self.db.execute('SELECT started_ms FROM channels WHERE channel = ?', (channel,)).fetchone()[0]

    def load(self, channel):
        """The channel's lines and notes, oldest first, with ``age_s`` instead of clock times."""
        with self.lock, self.db:
            self._purge()
            now = self._now_ms()
            lines = [dict(kind=kind, text=text, age_s=max(0, now - at) / 1000, **json.loads(meta))
                     for kind, text, at, meta in self.db.execute(
                         'SELECT kind, text, at_ms, meta_json FROM (SELECT * FROM spoken_ledger WHERE channel = ? '
                         'ORDER BY id DESC LIMIT ?) ORDER BY id', (channel, self.LEDGER_LIMIT))]
            notes = [dict(kind=kind, text=text, raw=bool(raw), age_s=max(0, now - at) / 1000)
                     for kind, text, raw, at in self.db.execute(
                         'SELECT kind, text, raw, at_ms FROM session_notes WHERE channel = ? ORDER BY position',
                         (channel,))]
            names = [row[0] for row in self.db.execute('SELECT name FROM session_names WHERE channel = ?', (channel,))]
        return dict(lines=lines, notes=notes, names=names)

    def bind(self, channel, clock):
        return JournalBinding(self, channel, clock)

    def channels(self):
        with self.lock:
            return [row[0] for row in self.db.execute('SELECT channel FROM channels ORDER BY last_ms DESC')]

    # -- the Memory tab: sessions (M11) ---------------------------------------------------------
    def between(self, lo_ms, hi_ms):
        """Spoken lines and notes written in [lo_ms, hi_ms], any channel, oldest first."""
        with self.lock:
            lines = [dict(at_ms=at, kind=kind, text=text) for at, kind, text in self.db.execute(
                'SELECT at_ms, kind, text FROM spoken_ledger WHERE at_ms BETWEEN ? AND ? ORDER BY id', (lo_ms, hi_ms))]
            notes = [dict(at_ms=at, kind=kind, text=text) for at, kind, text in self.db.execute(
                'SELECT at_ms, kind, text FROM session_notes WHERE at_ms BETWEEN ? AND ? ORDER BY channel, position',
                (lo_ms, hi_ms))]
        return lines, notes

    def counts(self):
        """at_ms of every saved line and note, to count them per session without reading the text."""
        with self.lock:
            return ([row[0] for row in self.db.execute('SELECT at_ms FROM spoken_ledger')],
                    [row[0] for row in self.db.execute('SELECT at_ms FROM session_notes')])

    def forget_between(self, lo_ms, hi_ms):
        """Delete the lines and notes written in [lo_ms, hi_ms] (deleted rows are zeroed on disk)."""
        with self.lock, self.db:
            removed = self.db.execute('DELETE FROM spoken_ledger WHERE at_ms BETWEEN ? AND ?', (lo_ms, hi_ms)).rowcount
            removed += self.db.execute('DELETE FROM session_notes WHERE at_ms BETWEEN ? AND ?', (lo_ms, hi_ms)).rowcount
        return removed

    def wipe(self):
        """Delete every channel's saved session (reset)."""
        with self.lock:
            with self.db:
                for table in ('spoken_ledger', 'session_notes', 'session_names', 'channels'):
                    self.db.execute(f'DELETE FROM {table}')
            self.db.execute('PRAGMA wal_checkpoint(TRUNCATE)')

    def close(self):
        with self.lock:
            self.db.close()


class JournalBinding:
    """The director's handle on one channel of a ``MemoryJournal``.

    Writes never raise: a database error is kept in ``journal.error`` and the session goes on
    from memory. A deep copy (the director's preview projection) gets no binding, so a
    projected line is never written.
    """

    def __init__(self, journal, channel, clock):
        self.journal, self.channel, self.clock = journal, channel, clock

    def __deepcopy__(self, memo):
        return None

    def _at_ms(self, at):
        return int(self.journal._now_ms() - max(0.0, self.clock() - at) * 1000)

    def _write(self, action):
        journal = self.journal
        try:
            with journal.lock, journal.db:
                action(journal.db)
                journal._touch(self.channel)
            journal.error = ''
            return True
        except (sqlite3.Error, ValueError) as error:
            journal.error = str(error) or type(error).__name__
            return False

    def line(self, entry):
        meta = json.dumps(dict(users=list(entry['users']), topics=entry['topics']), ensure_ascii=False)

        def write(db):
            db.execute('INSERT INTO spoken_ledger(channel, at_ms, kind, text, meta_json) VALUES(?,?,?,?,?)',
                       (self.channel, self._at_ms(entry['at']), entry['kind'], entry['text'], meta))
            db.execute('DELETE FROM spoken_ledger WHERE channel = ? AND id <= (SELECT id FROM spoken_ledger '
                       'WHERE channel = ? ORDER BY id DESC LIMIT 1 OFFSET ?)',
                       (self.channel, self.channel, self.journal.LEDGER_LIMIT))
        return self._write(write)

    def notes(self, items):
        rows = [(self.channel, index, self._at_ms(n['at']), n['kind'], n['text'], int(n['raw']))
                for index, n in enumerate(items)]

        def write(db):
            db.execute('DELETE FROM session_notes WHERE channel = ?', (self.channel,))
            db.executemany('INSERT INTO session_notes VALUES(?,?,?,?,?,?)', rows)
        return self._write(write)

    def name(self, name):
        """A viewer name seen this session: only to keep it out of the long-term store (M8.4).
        Deleted with the rest of the session, like the notes that already hold names."""
        return self._write(lambda db: db.execute('INSERT OR IGNORE INTO session_names VALUES(?, ?)',
                                                 (self.channel, name[:60])))

    def clear(self):
        return self._write(lambda db: self.journal._delete(self.channel))
