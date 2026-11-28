"""Short-term LIVE context: the last few comment/answer pairs that were actually spoken.

Rules:
- A pair enters only after its answer audio has played. Skipped, expired, filtered,
  errored or still-unplayed comments never enter.
- An interrupted answer keeps only the sentences that played, marked ``cut``.
- Only the ``limit`` newest pairs are kept (default 4). Older pairs are forgotten, so the
  model stays on what was just said instead of drifting back to an old topic.
- AI-initiated lines are kept apart (``proactive``) only to avoid repeating them.
"""
from collections import deque
import re
import time

from conversation import normalized, STOP


def terms(text):
    return set(w for w in re.findall(r'[^\W\d_]+', normalized(text or ''))
               if len(w) > 1 and w not in STOP)


def ago(seconds):
    seconds = max(0, int(seconds))
    if seconds < 45:
        return 'vừa xong'
    if seconds < 90:
        return '1 phút trước'
    return f'{round(seconds / 60)} phút trước'


_QUESTION_END = re.compile(r'\?[\s"\'”’)\]…!.~]*$')


def ends_with_question(text):
    """True when the spoken text closes on a question mark."""
    return bool(_QUESTION_END.search(str(text or '').strip()))


_SENTENCES = re.compile(r'(?<=[.!?…])\s+')


def strip_closing_question(text):
    """Drop trailing question sentences when something else is left to say; else unchanged."""
    sentences = [part for part in _SENTENCES.split(str(text or '').strip()) if part]
    while len(sentences) > 1 and ends_with_question(sentences[-1]):
        sentences.pop()
    return ' '.join(sentences) if sentences else str(text or '').strip()


def line(text, limit):
    text = ' '.join(str(text).split())
    return text if len(text) <= limit else text[:limit - 1].rstrip() + '…'


class LiveContextWindow:
    LIMIT = 4
    PROACTIVE_WINDOW = 600  # seconds: AI-started lines are remembered only to avoid repeating them
    QUESTION_CHARS = 220
    ANSWER_CHARS = 400

    def __init__(self, clock=time.monotonic, limit=LIMIT):
        self.clock = clock
        self.limit = max(1, int(limit))
        self.pairs = deque()
        self.proactive = deque(maxlen=5)
        self.fallen = deque(maxlen=16)  # pairs pushed out by newer ones, for session notes (M8.2)
        self.next_id = 1

    # -- writes -------------------------------------------------------------
    def add(self, *, kind, questions, answer, users=(), viewers=(), cut=False, at=None):
        answer = (answer or '').strip()
        if not answer:
            return None
        pair = dict(id=self.next_id, at=self.clock() if at is None else at, kind=kind,
                    questions=list(questions), answer=answer, users=tuple(users),
                    viewers=list(viewers), cut=bool(cut),
                    terms=terms(' '.join(list(questions) + [answer])))
        self.next_id += 1
        self.pairs.append(pair)
        self.prune()
        return pair['id']

    def add_proactive(self, kind, text):
        if text and text.strip():
            self.proactive.append(dict(at=self.clock(), kind=kind, text=text.strip()))

    def prune(self, now=None):
        now = self.clock() if now is None else now
        while len(self.pairs) > self.limit:
            self.fallen.append(self.pairs.popleft())
        while self.proactive and now - self.proactive[0]['at'] > self.PROACTIVE_WINDOW:
            self.proactive.popleft()

    def resize(self, limit):
        self.limit = max(1, int(limit))
        self.prune()

    def forget(self, pair_id):
        before = len(self.pairs)
        self.pairs = deque(p for p in self.pairs if p['id'] != pair_id)
        return len(self.pairs) != before

    def clear(self):
        self.pairs.clear()
        self.proactive.clear()
        self.fallen.clear()

    # -- reads --------------------------------------------------------------
    def __len__(self):
        self.prune()
        return len(self.pairs)

    def comment_pairs(self):
        self.prune()
        return [p for p in self.pairs if p['kind'] == 'comment']

    def thread(self, user, limit=3):
        self.prune()
        return [p for p in self.pairs if user in p['users']][-limit:]

    @classmethod
    def public(cls, pair, now):
        value = dict(questions=[line(q, cls.QUESTION_CHARS) for q in pair['questions']],
                     answer=line(pair['answer'], cls.ANSWER_CHARS))
        if pair['viewers']:
            value['viewers'] = pair['viewers']
        if pair['cut']:
            value['cut'] = True
        value['ago'] = ago(now - pair['at'])
        return value

    def render(self):
        """The newest pairs (at most ``limit``), oldest first, ready for the model."""
        now = self.clock()
        self.prune(now)
        return [self.public(p, now) for p in self.pairs]

    def asked_questions(self, count=4):
        """Closing questions of the AI's most recent lines, so they are not asked again."""
        found = []
        for text in self.recent_lines(count + 2):
            sentences = [part for part in _SENTENCES.split(text.strip()) if part]
            if sentences and ends_with_question(sentences[-1]):
                found.append(line(sentences[-1], 120))
        return found[-count:]

    def snapshot(self):
        now = self.clock()
        self.prune(now)
        return [dict(id=p['id'], kind=p['kind'], viewers=p['viewers'], questions=p['questions'],
                     answer=p['answer'], cut=p['cut'], age_s=round(now - p['at']))
                for p in self.pairs]

    def recent_lines(self, count=4):
        """The last ``count`` things the AI said (answers and proactive lines), oldest first."""
        self.prune()
        items = [(p['at'], p['answer']) for p in self.pairs] + [(p['at'], p['text']) for p in self.proactive]
        items.sort(key=lambda item: item[0])
        return [text for _, text in items[-count:]]

    def may_ask(self, count=3):
        """A question may close the next line only if none of the last ``count`` lines did."""
        return not any(ends_with_question(text) for text in self.recent_lines(count))

    def recent_openers(self):
        """First words of recent AI lines, used to avoid repeating the same opening."""
        self.prune()
        texts = [p['answer'] for p in self.pairs] + [p['text'] for p in self.proactive]
        return [' '.join(t.split()[:3]) for t in texts[-12:]]
