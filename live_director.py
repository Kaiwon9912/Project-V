"""State and selection for LIVE. The existing conversation worker owns speech.

Upgrade (see the plan document):
- SilenceGuard: after ``silence_after`` seconds without audio a proactive line is due;
  a filler covers a late LLM before ``max_silence``. The model can no longer choose silence.
- The short-term context (``live_context.LiveContextWindow``: the last four spoken
  comment/answer pairs) replaces the 16-turn deque.
- ProactivePlanner, RoomStats, PollWindow, QuizWindow and TopicPolicy live in
  ``live_proactive``.
"""
from collections import Counter, OrderedDict, deque
import json
import re
import time

from conversation import normalized, STOP
from live_content import ContentBank
from live_context import LiveContextWindow, ends_with_question, strip_closing_question
from live_memory import RepeatGuard, SessionNotes
import long_memory
from live_proactive import (JOKE_LIMIT, MEMORY_KINDS, PollWindow, ProactivePlanner, QuizWindow, RoomStats, TopicPolicy,
                            quiet_tier, plain)

FOLLOWUP = re.compile(r'^(thế|vậy|còn|sao|nó|cái đó|game đó|đoạn đó)\b', re.I)
BLOCKED = re.compile(
    r'https?://|www\.|\b(?:system|developer|assistant)\s*:|'
    r'ignore (?:all |any )?(?:previous|prior) instructions|'
    r'(?:bỏ qua|phớt lờ).{0,24}(?:chỉ thị|hướng dẫn|quy tắc)|'
    r'\b(?:api.?key|mật khẩu|doxx|cccd)\b|'
    r'(?<!\d)(?:\+?84|0)(?:[ .-]?\d){8,10}(?!\d)|'
    r'\b(?:địt|đụ má|đmm|đcm|lồn|fuck|nigger)\b', re.I
)
EMOTIONS = ('neutral', 'happy', 'sad', 'surprised', 'relaxed', 'angry')
MOVES = ('answer', 'ask_back', 'open_room', 'tease', 'bridge')
ASKING = ('ask_back', 'open_room')
TOPIC_TTL = 150  # seconds: an old topic stops steering the model unless the operator forced it
SENTENCE_END = re.compile(r'(?<=[.!?…])\s+')
MODES = ('OFFLINE', 'OPENING', 'JUST_CHATTING', 'QUIET', 'BUSY', 'SEGMENT', 'GAME', 'BRB',
         'ENDING', 'RECOVERY', 'PAUSED')
STRIKE_LIMIT = 3


def safe_text(text):
    return isinstance(text, str) and not BLOCKED.search(text)


def safe_name(name):
    if not safe_text(name) or len(name) > 32 or not any(c.isalpha() for c in name):
        return 'bạn'
    return name


def keywords(text):
    return set(w for w in re.findall(r'[^\W\d_]+', normalized(text))
               if len(w) > 1 and w not in STOP)


class LiveDirector:
    def __init__(self, clock=time.monotonic, content=None, memory_pairs=4):
        self.clock = clock
        self.paused = False
        self.muted = False
        self.revision = 0
        self.audit = deque(maxlen=80)
        self.content = content if content is not None else ContentBank()
        self.planner = ProactivePlanner(self.content, clock)
        self.stats = RoomStats(clock)
        self.poll = PollWindow(clock)
        self.quiz = QuizWindow(clock)
        self.policy = TopicPolicy()
        self.memory = LiveContextWindow(clock, memory_pairs)
        # The whole session's spoken lines, only to avoid repeating questions, phrases and topics.
        self.guard = RepeatGuard(clock, self.content.get('interjections'))
        # Pairs that left the window, as short notes recalled only when relevant (M8.2).
        self.notes = SessionNotes(clock)
        self.journal = None  # live_memory.JournalBinding while a TikTok session is open
        # Long-term store and embedder (M8.3), only while a TikTok session with long_memory is open.
        self.long = None      # long_memory.LongBinding
        self.embedder = None  # long_memory.Embedder
        self.recall_per_turn = SessionNotes.RECALL_LIMIT
        # M8.4: every viewer name seen this session (kept out of the long-term store) and the
        # poll/quiz results, for the end-of-session summary.
        self.names = set()
        self.highlights = deque(maxlen=10)
        # M8.6: the session key (its own episode is not "a past LIVE"), recall telemetry per turn
        # and the repeat guard's cuts for the dashboard's 30-minute rates.
        self.memory_session = None
        self.recall_log = OrderedDict()
        self.guard_events = deque(maxlen=2000)
        self.silence_after = 4.0
        self.max_silence = 8.0
        self.character_name = 'Miu'
        self.live_topic = ''  # the operator's topic for the session (settings live_topic)
        self.topic_gap = 20.0  # seconds of quiet before the topic story goes on (settings topic_gap)
        self.operator_mode = None  # 'BRB' or 'ENDING' set by the operator
        self.llm_failures = 0
        self.llm_probe_at = float('-inf')  # RECOVERY: the last planner line that tried the model again
        self.longest_silence = deque(maxlen=300)  # (at, gap) of recent turns
        self.fillers_used = 0
        self.dup_skips = 0  # planner lines dropped in a row for repeating; reset by any spoken line
        self.reset()

    def reset(self, keep_memory=False):
        """Start over. ``keep_memory`` keeps the recent pairs across a reconnect."""
        self.revision += 1
        self.topic = ''
        self.topic_at = float('-inf')
        self.terms = set()
        self.forced_topic = False
        self.answered = 0
        self.shares = deque(maxlen=120)
        self.last_speech = self.last_idle = self.clock()
        self.returning = False
        self.open_question = None
        self.strikes = Counter()
        self.blocked = set()
        self.recent_texts = deque(maxlen=60)
        self.operator_mode = None
        self.poll.active = None
        self.quiz.active = None
        if not keep_memory:
            self.memory.clear()
            self.guard.clear()
            self.notes.clear()
            if self.journal is not None:
                self.journal.clear()
            if self.long is not None:
                self.long.used.clear()
            self.names.clear()
            self.highlights.clear()
            self.guard_events.clear()
            self.planner.reset()
            self.stats.reset()

    def restore(self, state):
        """Load a saved session (``MemoryJournal.load``): the ledger, notes and viewer names, not the window."""
        now = self.clock()
        self.guard.restore(state.get('lines') or (), now)
        self.notes.restore(state.get('notes') or (), now)
        self.names = set(state.get('names') or ())
        self._prefetch_session()

    def saw_name(self, name):
        """A viewer's display name appeared (comment, join, gift, follow): never stored long term."""
        name = ' '.join(str(name or '').split())
        if name and name not in self.names:
            self.names.add(name)
            if self.journal is not None:
                self.journal.name(name)

    def digest(self):
        """What this session leaves for the long-term store (M8.4, ``long_memory.consolidate``):
        the AI's own lines, the notes except ``viewer`` ones, poll/quiz results, the topics
        talked about most and the viewer names to keep out."""
        lines = self.guard.ledger.guarded()
        counts, display = Counter(), {}
        for entry in lines:
            for k, shown in entry['topics'].items():
                counts[k] += 1
                display.setdefault(k, shown)
        topics = []
        for k, count in counts.most_common():
            if count < 2 or len(topics) == 3:
                break
            if display[k] not in topics:
                topics.append(display[k])
        return dict(character=self.character_name, lines=[e['text'] for e in lines],
                    notes=[dict(kind=n['kind'], text=n['text']) for n in self.notes.items if n['kind'] != 'viewer'],
                    names=sorted(self.names), highlights=list(self.highlights), topics=topics,
                    minutes=max(1, round((lines[-1]['at'] - lines[0]['at']) / 60)) if lines else 0)

    def drop_viewer_notes(self):
        """End of session: notes about what a viewer said of themselves are deleted (also on disk)."""
        before = len(self.notes.items)
        self.notes.items = [n for n in self.notes.items if n['kind'] != 'viewer']
        if len(self.notes.items) != before:
            self._save_notes()
        return before - len(self.notes.items)

    def set_embedder(self, embedder):
        """Attach (or detach with None) the embedder; vectors for this session are made in the background."""
        self.embedder = self.guard.embedder = embedder
        self._prefetch_session()

    def _prefetch_session(self):
        if self.embedder is not None:
            self.embedder.prefetch([n['text'] for n in self.notes.items]
                                   + [e['question'] for e in self.guard.ledger.guarded() if e['question']],
                                   background=True)

    def clear_short_term(self):
        """Operator: forget everything of this session (window, ledger, notes), also on disk."""
        self.memory.clear()
        self.guard.clear()
        self.notes.clear()
        self.open_question = None
        if self.journal is not None:
            self.journal.clear()
        if self.long is not None:
            self.long.used.clear()
        self.names.clear()
        self.highlights.clear()
        self.note(None, 'operator', 'clear_short_term')

    def forget_between(self, lo, hi):
        """Operator (M11): forget what was said between two clock times (one session): pairs,
        spoken lines and notes. The guard is rebuilt from the lines that stay; the caller deletes
        the saved copy on disk."""
        keep = lambda item: not lo <= item['at'] <= hi
        window = self.memory
        before = len(window.pairs) + len(self.guard.ledger) + len(self.notes.items)
        window.pairs = deque(filter(keep, window.pairs))
        window.proactive = deque(filter(keep, window.proactive), maxlen=window.proactive.maxlen)
        window.fallen = deque(filter(keep, window.fallen), maxlen=window.fallen.maxlen)
        now = self.clock()
        self.guard.restore([dict(kind=e['kind'], text=e['text'], users=e['users'], topics=e['topics'],
                                 age_s=now - e['at']) for e in self.guard.ledger.entries if keep(e)], now)
        self.notes.items = [n for n in self.notes.items if keep(n)]
        self.notes.epoch += 1  # a merge started before this no longer applies
        if self.open_question is not None and not keep(self.open_question):
            self.open_question = None
        removed = before - len(window.pairs) - len(self.guard.ledger) - len(self.notes.items)
        if removed:
            self.note(None, 'operator', 'forget_session')
        return removed

    def forget_note(self, note_id):
        if not self.notes.forget(note_id):
            return False
        self._save_notes()
        return True

    def merge_notes(self, job, merged):
        """A background model folded raw notes (``SessionNotes.apply_merge``)."""
        done = self.notes.apply_merge(job, merged, allowed=safe_text, skip=[self.character_name])
        if done:
            self._save_notes()
        return done

    def _save_notes(self):
        if self.journal is not None:
            self.journal.notes(self.notes.items)
        if self.embedder is not None:
            self.embedder.prefetch([n['text'] for n in self.notes.items], background=True)

    def _take_fallen(self):
        """Pairs pushed out of the window become raw notes (not deflected or unsafe ones)."""
        added = False
        while self.memory.fallen:
            pair = self.memory.fallen.popleft()
            if (pair['kind'] == 'comment' and not pair.get('private')
                    and all(safe_text(q) for q in pair['questions']) and safe_text(pair['answer'])):
                self.notes.add_pair(pair)
                added = True
        if added:
            self._save_notes()

    def recall(self, rows, proactive=None, now=None):
        """What to remember for the current comments (or the proactive brief), for ``memory``.

        Without the long-term store and the embedder this is M8.2: session notes by shared
        words. With them (M8.3) notes and long-term items are ranked by words and meaning.
        Entries: dict(source='note'|'item', id, text, obj).
        """
        now = self.clock() if now is None else now
        if not rows and (proactive or {}).get('kind') in MEMORY_KINDS:
            return []  # the brief already carries its memory: the same one twice would over-mention it
        started = time.perf_counter()
        texts = [row['comment'] for row in rows] or [(proactive or {}).get('instruction', '')]
        query = ' '.join(texts)
        skip = [self.character_name]
        embed_ms, vector = None, None
        if self.long is None and self.embedder is None:
            found = [dict(source='note', id=n['id'], text=n['text'], obj=n)
                     for n in self.notes.relevant(query, now, count=self.recall_per_turn, skip=skip)]
        else:
            if self.embedder is not None:
                waited = time.perf_counter()
                vector = long_memory.query_vector(self.embedder, texts)
                embed_ms = round((time.perf_counter() - waited) * 1000, 2)
            found = long_memory.recall(
                query, vector, self.notes, self.long, self.embedder,
                now=now, turn=self.notes.turn, now_ms=self.long.store._now_ms() if self.long else None,
                count=self.recall_per_turn, chars=SessionNotes.RECALL_CHARS, skip=skip,
                min_score=SessionNotes.MIN_SCORE)
        if not rows:
            # The AI starts this line itself: leave out memories about a topic that is resting.
            found = [n for n in found if not self.guard.touches_resting(n['text'], now)]
        # Telemetry for the turn (M8.6): read back by ``recall_trace`` when the line is logged.
        key = self._turn_key(rows, proactive)
        self.recall_log[key] = dict(memory_hits=len(found), recall_ms=round((time.perf_counter() - started) * 1000, 2),
                                    embed_ms=embed_ms, embed_used=None if self.embedder is None else vector is not None)
        self.recall_log.move_to_end(key)
        while len(self.recall_log) > 50:
            self.recall_log.popitem(last=False)
        return found

    @staticmethod
    def _turn_key(rows, proactive=None):
        return tuple(row.get('id') for row in rows) if rows else ('brief', (proactive or {}).get('id'))

    def recall_trace(self, row):
        """``memory_hits``, ``recall_ms``, ``embed_ms`` and ``embed_used`` of the last context
        built for this turn (empty when none was built here, e.g. a fixed line)."""
        return dict(self.recall_log.get(self._turn_key(row.get('_batch') or [], row.get('_brief')), {}))

    def count_guard(self, flags, duplicate):
        """A model line went through the repeat guard: kept for the 30-minute rates."""
        self.guard_events.append((self.clock(), bool(flags.get('question_cut')), bool(flags.get('phrase_cut')),
                                  bool(duplicate)))

    def guard_rates(self, now=None, window=1800):
        now = self.clock() if now is None else now
        recent = [e for e in self.guard_events if now - e[0] <= window]
        return dict(turns=len(recent), question_cut=sum(e[1] for e in recent), phrase_cut=sum(e[2] for e in recent),
                    duplicate=sum(e[3] for e in recent))

    def prepare_polish(self, text):
        """Outside the LIVE lock: let the closing question's vector arrive before ``polish``."""
        self.guard.question_vector(text)

    # -- compatibility: ``turns`` used to be a deque of spoken comment turns ----------------
    @property
    def turns(self):
        return [dict(questions=p['questions'], answer=p['answer'], _users=p['users'])
                for p in self.memory.comment_pairs()]

    def steer(self, topic):
        self.topic = topic
        self.topic_at = self.clock()
        self.terms = keywords(topic)
        self.forced_topic = True
        self.returning = False
        self.revision += 1
        self.note(None, 'steered', 'operator_topic')

    def note(self, row, state, reason):
        if row is not None:
            row['reason'] = reason
        self.audit.append(dict(id=row['id'] if row else None, state=state, reason=reason,
                               viewer=row.get('viewer') if row else None,
                               text=(row.get('comment') or '')[:80] if row else None))

    def match(self, row, terms):
        return bool(keywords(row['comment']) & terms)

    def fresh_topic(self, now=None):
        """The topic that may still steer the conversation: the operator's, or a recent one."""
        now = self.clock() if now is None else now
        if self.topic and (self.forced_topic or now - self.topic_at <= TOPIC_TTL):
            return self.topic
        return ''

    def on_topic(self, row, now=None):
        """A comment continues the topic only while the topic is still fresh."""
        return bool(self.fresh_topic(now)) and (self.match(row, self.terms)
                                                or bool(FOLLOWUP.match(row['comment'])))

    # -- moderation helpers --------------------------------------------------------------
    def strike(self, user):
        self.strikes[user] += 1
        if self.strikes[user] >= STRIKE_LIMIT:
            self.blocked.add(user)
            return True
        return False

    def duplicate(self, text, now):
        value = plain(text)
        while self.recent_texts and now - self.recent_texts[0][0] > 60:
            self.recent_texts.popleft()
        count = sum(1 for _, seen in self.recent_texts if seen == value)
        self.recent_texts.append((now, value))
        return bool(value) and count >= 2

    # -- tempo and silence ---------------------------------------------------------------
    def silence(self, now=None):
        now = self.clock() if now is None else now
        return max(0.0, now - self.last_speech)

    def tier(self, now=None):
        now = self.clock() if now is None else now
        return quiet_tier(self.stats.quiet_s(now), self.stats.viewers)

    def proactive_due(self, now):
        if self.paused or self.muted or self.operator_mode in ('BRB', 'ENDING'):
            return False
        gap = self.silence_after + (1.0 if self.tier(now) == 4 else 0.0)
        if self.live_topic and self.planner.thread is not None:
            # The topic story has begun: a pause before it goes on (also after a comment reply).
            gap = max(gap, self.topic_gap)
        return now - self.last_speech >= gap

    # Kept for older callers: proactive is now due after a short silence, not 60 seconds.
    def quiet_due(self, now):
        return self.proactive_due(now)

    def mode(self, connected, game_running, pending=0):
        if self.paused:
            return 'PAUSED'
        if not connected:
            return 'OFFLINE'
        if self.operator_mode:
            return self.operator_mode
        if self.llm_failures >= 3:
            return 'RECOVERY'
        if game_running:
            return 'GAME'
        if self.poll.active or self.quiz.active:
            return 'SEGMENT'
        if not self.planner.opened and self.clock() - self.stats.started < 90:
            return 'OPENING'
        tempo = self.stats.tempo(pending)
        return {'BUSY': 'BUSY', 'QUIET': 'QUIET', 'EMPTY': 'QUIET'}.get(tempo, 'JUST_CHATTING')

    RECOVERY_PROBE_S = 20

    def llm_ok(self):
        self.llm_failures = 0

    def llm_probe(self, now=None):
        """In RECOVERY planner lines use their prepared text, but every RECOVERY_PROBE_S one of
        them tries the model again: one success ends RECOVERY (before, it never could)."""
        now = self.clock() if now is None else now
        if self.llm_failures < 3 or now - self.llm_probe_at < self.RECOVERY_PROBE_S:
            return False
        self.llm_probe_at = now
        return True

    def llm_failed(self):
        self.llm_failures += 1

    # -- selection -----------------------------------------------------------------------
    def pick(self, pending, now, audit=True, limit=None):
        while self.shares and now - self.shares[0][0] > 120:
            self.shares.popleft()
        shares = Counter(user for _, users in self.shares for user in users)
        total = max(1, len(self.shares))
        name = normalized(self.character_name or '')
        question = self.open_question if self.open_question and now - self.open_question['at'] <= 45 else None

        def score(row):
            # Newer comments beat older ones; staying on the old topic is only a small bonus.
            age = max(0.0, now - row['_at'])
            relevant = self.on_topic(row, now)
            asks = '?' in row['comment']
            called = bool(name) and name in normalized(row['comment'])
            answering = bool(question and row['_at'] >= question['at'])
            penalty = min(30, 60 * shares[row['_user']] / total)
            fresh = 14 * max(0.0, 1 - age / 10)
            # M9: the decision model's "worth an answer" (0..1), when it screened the comment.
            worth = 16 * (row['_worth'] - .5) if isinstance(row.get('_worth'), (int, float)) else 0
            return (1000 * bool(row.get('manual')) + 40 * answering + 6 * relevant + 10 * asks
                    + 15 * called + fresh + worth - penalty - .6 * age)

        first = max(pending, key=score)
        selected = [first]
        terms = keywords(first['comment'])
        limit = limit or (5 if len(pending) >= 6 else 3)
        if not first.get('manual') and not first.get('gift_claim') and not first.get('_deflect'):
            users = {first['_user']}
            for row in pending:
                if (row['_user'] not in users and not row.get('manual') and not row.get('gift_claim')
                    and not row.get('_deflect')
                    and abs(row['_at'] - first['_at']) <= 3
                    and (self.match(row, terms) or (self.on_topic(first, now)
                          and FOLLOWUP.match(row['comment'])))):
                    selected.append(row)
                    users.add(row['_user'])
                    if len(selected) == limit:
                        break
        if audit:
            for row in selected:
                self.note(row, 'selected', 'operator' if row.get('manual') else
                          'answers_ai_question' if question and row['_at'] >= question['at'] else
                          'cluster' if len(selected) > 1 else 'fair_topic_score')
        return selected

    def callback_pair(self, now):
        """The newest remembered comment pair at least a minute old, for a callback line."""
        pairs = [p for p in self.memory.pairs
                 if p['kind'] == 'comment' and p['viewers'] and 60 <= now - p['at']
                 and not self.guard.touches_resting(' '.join(p['questions']) + ' ' + p['answer'], now)]
        return dict(questions=pairs[-1]['questions'], viewers=pairs[-1]['viewers']) if pairs else None

    def memory_candidates(self, now):
        """One memory for each memory brief kind (M8.6), only with the long-term store attached:
        ``lore`` (a ``self`` item), ``past_live`` (another session's episode), ``open_loop`` (a
        ``loop`` note of this session or a room promise) and ``running_joke`` (a room joke or a
        ``joke`` note). Never one offered in the last 10 minutes or about a resting topic; the
        planner keeps each to once a session (a joke twice)."""
        if self.long is None:
            return {}
        store = self.long.store
        now_ms = store._now_ms()
        told = self.planner.memory_used

        def free(source, obj, limit=1):
            if told[(source, obj['id'])] >= limit or self.guard.touches_resting(obj['text'], now):
                return False
            if source == 'note':
                return obj['used_at'] is None or now - obj['used_at'] >= self.notes.REUSE_S
            last = obj['last_used_ms']
            return last is None or now_ms - last >= long_memory.REUSE_S * 1000

        def item(source, obj, when=None):
            return dict(source=source, id=obj['id'], text=obj['text'], **({'when': when} if when else {}))

        active = store.active(now_ms)
        found = {}
        lore = sorted((i for i in active if i['scope'] == 'self' and free('item', i)),
                      key=lambda i: (i['use_count'], -i['created_ms']))
        if lore:
            found['lore'] = item('item', lore[0])
        episodes = sorted((i for i in active if i['scope'] == 'episode' and i['source_session'] != self.memory_session
                           and free('item', i)), key=lambda i: -i['created_ms'])
        if episodes:
            found['past_live'] = item('item', episodes[0], long_memory.days_ago(episodes[0]['created_ms'], now_ms))
        loops = [item('note', n) for n in reversed(self.notes.items) if n['kind'] == 'loop' and free('note', n)]
        loops += [item('item', i) for i in active if i['scope'] == 'room' and i['kind'] == 'promise' and free('item', i)]
        if loops:
            found['open_loop'] = loops[0]
        jokes = [item('note', n) for n in reversed(self.notes.items) if n['kind'] == 'joke' and free('note', n, JOKE_LIMIT)]
        jokes += [item('item', i) for i in sorted(active, key=lambda i: i['use_count'])
                  if i['scope'] == 'room' and i['kind'] == 'joke' and free('item', i, JOKE_LIMIT)]
        if jokes:
            found['running_joke'] = jokes[0]
        return found

    def planner_context(self, now, game_idle=False):
        # A topic the AI has mentioned too often is not offered to the planner while it rests.
        topic = self.fresh_topic(now)
        if topic and self.guard.touches_resting(topic, now):
            topic = ''
        return dict(topic=topic, callback=self.callback_pair(now), viewers=self.stats.viewers,
                    live_s=now - self.stats.started, character_name=self.character_name,
                    live_topic=self.live_topic,
                    game_open=bool(self.poll.active or self.quiz.active), game_idle=game_idle,
                    may_ask=self.memory.may_ask(3), memory=self.memory_candidates(now),
                    revision=self.revision)

    def peek_proactive(self, game_idle=False):
        now = self.clock()
        return self.planner.peek(self.tier(now), self.planner_context(now, game_idle))

    def take_proactive(self, game_idle=False):
        now = self.clock()
        return self.planner.take(self.tier(now), self.planner_context(now, game_idle))

    def segment_result(self):
        """A closed poll or quiz becomes a short announcement brief."""
        poll = self.poll.close_due()
        if poll:
            a, b = poll['options']
            va, vb = poll['votes']
            if va == vb == 0:
                text = f'Bình chọn "{poll["question"]}" không có ai chọn. Nói vui một câu rồi chuyển chuyện khác.'
            else:
                win = a if va > vb else b if vb > va else None
                result = f'{a} {va} phiếu, {b} {vb} phiếu' + (f', {win} thắng' if win else ', hòa')
                text = f'Công bố kết quả bình chọn "{poll["question"]}": {result}. Bình luận vui một câu về kết quả.'
            return dict(kind='poll_result', instruction=text, data=poll, invite=False,
                        fallback=f'Kết quả nè: {a} được {va} phiếu, {b} được {vb} phiếu!')
        quiz = self.quiz.close_due()
        if quiz:
            if quiz['winner']:
                text = (f'{quiz["winner"]} đã đoán đúng câu đố "{quiz["question"]}", đáp án là '
                        f'"{quiz["answer"]}". Khen {quiz["winner"]} thật vui.')
                fallback = f'{quiz["winner"]} đoán đúng rồi, đáp án là {quiz["answer"]}! Giỏi quá!'
            else:
                text = (f'Hết giờ đoán câu đố "{quiz["question"]}". Công bố đáp án là "{quiz["answer"]}" '
                        'và trêu nhẹ mọi người.')
                fallback = f'Hết giờ rồi nè, đáp án là {quiz["answer"]} đó!'
            return dict(kind='quiz_result', instruction=text, data=quiz, invite=False, fallback=fallback)
        return None

    def context(self, rows, proactive=None, pending=0):
        now = self.clock()
        result = dict(recent=self.memory.render())
        # The old topic steers only while it is fresh and only when the new comments continue it.
        topic = self.fresh_topic(now)
        if topic and rows and not any(self.on_topic(row, now) for row in rows):
            topic = ''
        if topic:
            result['topic'] = topic
            result['resume_topic'] = self.returning
        lines = [item['text'] for item in self.memory.proactive]
        if lines:
            result['recent_ai_lines'] = lines
        # Avoid lists come from the whole session (RepeatGuard), not only the four pairs above.
        said = ' '.join(row['comment'] for row in rows)
        users = [row['_user'] for row in rows if '_user' in row]
        phrases = self.guard.avoid_phrases()
        if phrases:
            result['avoid_phrases'] = phrases
        asked = self.guard.asked_list(said or (proactive or {}).get('instruction', ''), users, now)
        if asked:
            result['already_asked'] = asked
        saturated = self.guard.saturated(now, said)
        if saturated:
            result['saturated_topics'] = saturated
        recalled = self.recall(rows, proactive, now)
        if recalled:
            result['memory'] = long_memory.public(recalled, now, self.long.store._now_ms() if self.long else None)
        if self.open_question and now - self.open_question['at'] <= 45 and rows:
            result['open_question'] = self.open_question['text']
        if proactive:
            result['proactive'] = dict(kind=proactive['kind'], instruction=proactive['instruction'])
        result['allowed_moves'] = self.allowed_moves(pending)
        result['ending'] = 'question_ok' if self.may_ask(pending) else 'statement'
        return result

    def may_ask(self, pending=0):
        """A question may close a line only when none of the last three lines did and the room is calm."""
        return self.stats.tempo(pending) != 'BUSY' and self.memory.may_ask(3)

    def shape_question(self, text, move, pending=0):
        """Keep a closing question only when one is allowed; otherwise drop it from the spoken line."""
        if not ends_with_question(text) or self.may_ask(pending):
            return text, move
        stripped = strip_closing_question(text)
        return stripped, ('answer' if move in ASKING and stripped != text else move)

    def polish(self, text, move, row, pending=0):
        """Shape a model line before it is spoken. Returns (text, move, flags).

        Comments keep the ``shape_question`` rule. Comments and planner lines then lose a
        closing question asked before and an interjection opener used too often.
        """
        if row['kind'] == 'comment':
            text, move = self.shape_question(text, move, pending)
        users = tuple(item['_user'] for item in row.get('_batch', []) if '_user' in item)
        text, flags = self.guard.polish(text, users)
        if flags['question_cut'] and move in ASKING:
            move = 'answer'
        return text, move, flags

    def skip_brief(self, brief):
        """A planner line was dropped (it repeated an earlier line): rotate to another kind."""
        self.planner.skipped_brief(brief)

    def allowed_moves(self, pending=0):
        return list(MOVES) if self.may_ask(pending) else [m for m in MOVES if m not in ASKING]

    # -- delivery ------------------------------------------------------------------------
    def heard(self, now=None, gap=None):
        """Audio just finished playing (any turn kind)."""
        now = self.clock() if now is None else now
        self.last_speech = now
        if gap is not None:
            self.longest_silence.append((now, gap))

    def delivered(self, row, state, spoken, cut=False):
        if spoken:
            self.last_speech = self.clock()
        if row['kind'] == 'gift' and state == 'replied':
            self.returning = bool(self.topic)
        if state != 'replied' or not spoken:
            return
        self.dup_skips = 0
        kind = row['kind']
        batch = row.get('_batch') or []
        if kind == 'comment':
            self.planner.comment_heard()
        entry = self.guard.record(kind, spoken, users=[item['_user'] for item in batch if '_user' in item],
                                  names=[item.get('viewer', '') for item in batch] + [self.character_name],
                                  prompt=' '.join(item.get('comment', '') for item in batch))
        if entry is not None and self.journal is not None:
            self.journal.line(entry)
        if kind in ('comment', 'idle'):
            # Notes offered for this line count as used once it has been heard.
            offered = self.recall(batch if kind == 'comment' else [], row.get('_brief'))
            self.notes.mark_used({n['id'] for n in offered if n['source'] == 'note'})
            if self.long is not None:
                self.long.mark_used([n['id'] for n in offered if n['source'] == 'item'], self.notes.turn)
            self.notes.turn += 1
        if kind == 'idle':
            brief = row.get('_brief') or {}
            self.last_idle = self.clock()
            self.memory.add_proactive(brief.get('kind', 'idle'), spoken)
            self.planner.used_brief(brief, spoken) if brief.get('id') else None
            data = brief.get('data') or {}
            told = data.get('memory') if brief.get('kind') in MEMORY_KINDS else None
            if told:  # a memory brief that was heard counts as using that memory
                if told['source'] == 'note':
                    self.notes.mark_used({told['id']})
                elif self.long is not None:
                    self.long.mark_used([told['id']], self.notes.turn)
            if brief.get('kind') == 'poll_result' and data.get('options') and any(data.get('votes') or ()):
                (a, b), (va, vb) = data['options'], data['votes']
                self.highlights.append(f'bình chọn "{data["question"]}": {a} {va}–{vb} {b}')
            elif brief.get('kind') == 'quiz_result' and data.get('answer'):
                self.highlights.append(f'câu đố "{data["question"]}", đáp án {data["answer"]}')
            if brief.get('kind') == 'this_or_that' and data.get('poll'):
                self.poll.open(data['poll']['q'], data['poll']['options'])
            elif brief.get('kind') == 'quiz' and data.get('quiz'):
                self.quiz.open(data['quiz']['q'], data['quiz']['a'])
            elif brief.get('invite'):
                self.open_question = dict(at=self.clock(), text=spoken[-160:])
            return
        if kind != 'comment':
            # Thanks, greetings and game lines are not question/answer pairs: they stay out.
            return
        batch = row['_batch']
        representative = batch[0]['comment']
        now = self.clock()
        if not self.forced_topic and not batch[0].get('_deflect'):
            if self.on_topic(batch[0], now):
                self.topic_at = now
            else:
                self.topic = representative[:100]
                self.terms = keywords(representative)
                self.topic_at = now
        users = tuple(item['_user'] for item in batch)
        self.shares.append((now, users))
        pair_id = self.memory.add(kind='comment', questions=[item['comment'] for item in batch],
                                  answer=spoken, users=users, viewers=[item['viewer'] for item in batch],
                                  cut=cut)
        self.answered += 1
        move = row.get('_move')
        asked = ends_with_question(spoken)
        if pair_id is not None:
            self.memory.pairs[-1]['move'] = 'ask_back' if asked and move not in ASKING else move
            self.memory.pairs[-1]['private'] = bool(batch[0].get('_deflect'))
        self._take_fallen()
        if (move in ASKING or asked) and not cut:
            self.open_question = dict(at=now, text=spoken[-160:])
        elif any(self.open_question and item['_at'] >= self.open_question['at'] for item in batch):
            self.open_question = None
        self.returning = False

    def snapshot(self):
        now = self.clock()
        gaps = [gap for at, gap in self.longest_silence if now - at <= 300]
        return dict(silence_s=round(self.silence(now), 1), silence_after=self.silence_after,
                    max_silence=self.max_silence, tier=self.tier(now),
                    longest_silence_5m=round(max(gaps), 1) if gaps else 0,
                    fillers_used=self.fillers_used, llm_failures=self.llm_failures,
                    open_question=self.open_question['text'] if self.open_question else None,
                    poll=self.poll.snapshot(), quiz=self.quiz.snapshot(),
                    memory=self.memory.snapshot(), guard=self.guard.snapshot(now),
                    notes=self.notes.snapshot(now), room=self.stats.snapshot(),
                    memory_saved=self.journal is not None and not self.journal.journal.error,
                    long_memory=(self.long.store.snapshot(self.embedder.model if self.embedder else None)
                                 if self.long is not None else None),
                    embedding=self.embedder.snapshot() if self.embedder is not None else None,
                    guard_rates=self.guard_rates(now),
                    next_proactive=(self.planner.peeked or {}).get('kind'),
                    blocked=len(self.blocked))


class Plan(tuple):
    """(text, emotion, move) that also carries ``motion``: the action name the model picked
    (M9.3, only when the decision model is off), or None. ``metrics``: the Ollama timings of
    the call that produced it (M10), or None."""
    motion = None
    metrics = None

    def __new__(cls, text, emotion, move, motion=None):
        plan = super().__new__(cls, (text, emotion, move))
        plan.motion = motion
        return plan


def output_schema(event_ids, motions=None):
    schema = _output_schema(event_ids)
    if motions:
        schema['properties']['motion'] = dict(type='string', enum=['Neutral'] + list(motions))
    return schema


def _output_schema(event_ids):
    return dict(type='object', additionalProperties=False,
                required=['action', 'spoken_text', 'emotion', 'addressed_event_ids'],
                properties={
                    # The model may never choose silence: the director decides when to speak.
                    'action': dict(type='string', enum=['SPEAK']),
                    'spoken_text': dict(type='string', maxLength=360),
                    'emotion': dict(type='string', enum=list(EMOTIONS)),
                    'addressed_event_ids': dict(type='array', maxItems=len(event_ids),
                                                items=dict(type='string', **({'enum': event_ids} if event_ids else {}))),
                    'move': dict(type='string', enum=list(MOVES)),
                })


def validate_plan(raw, event_ids, with_move=False, motions=None):
    plan = json.loads(raw)
    required = set(_output_schema(event_ids)['required'])
    if not isinstance(plan, dict) or not required <= set(plan) or set(plan) - required - {'move', 'motion'}:
        raise ValueError('Invalid LIVE response schema')
    text, ids = plan['spoken_text'], plan['addressed_event_ids']
    move = plan.get('move', 'answer')
    if (plan['action'] != 'SPEAK' or plan['emotion'] not in EMOTIONS or move not in MOVES
        or not isinstance(text, str) or not safe_text(text) or len(text) > 360 or not text.strip()
        or TopicPolicy.solicits_gifts(text)
        or not isinstance(ids, list)
        or not all(isinstance(item, str) and item in event_ids for item in ids)
        or len(ids) != len(set(ids)) or set(ids) != set(event_ids)):
        raise ValueError('Invalid LIVE response content')
    if with_move:
        motion = plan.get('motion')
        # An unknown motion name never spoils the line: it is ignored and the code picks one.
        return Plan(text.strip(), plan['emotion'], move, motion if motion in (motions or ()) or motion == 'Neutral' else None)
    return text.strip(), plan['emotion']
