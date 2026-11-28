"""M9: varied LIVE body motions and comment screening.

- ``Decider`` talks to an Ollama *decision* model (default ``d3``): ``POST /v1/systemone``
  scores labels (``choice``) or answers yes/no (``noul``) without generating text, in about
  0.1 s once loaded.
- ``ActionChooser`` picks a motion for each LIVE line from the enabled rows of
  ``ActionSettings`` (Hành động AI → VRMA). The decision model ranks the motions while the
  voice is being synthesized; the cue is only read when the audio starts, so speech never
  waits for it. Without the model (or when it is late) a plain rule picks: rows whose
  emotion matches the line, least used first. Motions used in the last lines are left out.
- ``noise_reason`` drops emoji-only, symbol-only, number-only and one-letter-repeated
  comments; ``CommentScreen`` asks the decision model, in the background, whether a queued
  comment is spam and whether it is worth an answer.
- M9.2 ``Brain``: the d3 switch (LIVE setting ``decider``). Off: the model is unloaded from
  Ollama (frees ~6 GB of VRAM), motions come from ``intent_rows`` (keywords of the line matched
  to action names) and the rule pick, and comments get ``rule_worth`` instead of the model.
- M10: d3 is off by default. ``EmbedScreen`` scores comments from their bge-m3 vector with
  ``ScreenModel`` (logistic regressions trained by ``tools/train_comment_screen.py``); it ranks
  comments and never drops them.
"""
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor
import os
import random
import re
import threading
import time
import unicodedata

GENERIC_CUE = 'Phản hồi LIVE'
NONE_LABEL = 'none'
NONE_TEXT = 'Không cần động tác, chỉ đứng nói bình thường'
ACTION_QUESTION = 'Động tác cơ thể nào của VTuber hợp nhất khi nói câu này?'
SPAM_QUESTION = 'Bình luận này là spam, quảng cáo, chỉ có icon/emoji hoặc vô nghĩa?'
WORTH_QUESTION = ('Bình luận này có nội dung đáng để streamer trả lời '
                  '(câu hỏi, ý kiến, lời chào, lời khen)?')
KIND_TEXT = dict(comment='trả lời bình luận', idle='tự nói khi phòng yên', join='chào người mới vào',
                 thanks='cảm ơn người xem', gift='cảm ơn quà')
MOVE_TEXT = dict(answer='trả lời', ask_back='hỏi lại người xem', open_room='hỏi cả phòng',
                 tease='trêu nhẹ', bridge='chuyển sang chủ đề mới')


def _host():
    """Base URL of the local Ollama server, from ``OLLAMA_HOST`` like the ollama client."""
    host = (os.getenv('OLLAMA_HOST') or '').strip().rstrip('/') or '127.0.0.1:11434'
    if '://' not in host:
        host = 'http://' + host
    scheme, rest = host.split('://', 1)
    netloc = rest.split('/', 1)[0]
    if netloc.startswith('0.0.0.0'):
        netloc = '127.0.0.1' + netloc[len('0.0.0.0'):]
    if ':' not in netloc:
        netloc += ':11434'
    return scheme + '://' + netloc


class Decider:
    """Client of an Ollama decision model. ``post(body) -> dict`` can be injected (tests)."""

    def __init__(self, model='d3', host=None, timeout=3.0, post=None):
        self.model = model
        self.url = (host or _host()) + '/v1/systemone'
        self.timeout = timeout
        self.post = post
        self.lock = threading.Lock()
        self.failures = 0
        self.calls = 0
        self.last_ms = None
        self.disabled_until = 0.0

    def healthy(self):
        return time.monotonic() >= self.disabled_until

    def ask(self, state, questions):
        """The answers dict of one request; raises on any failure (callers fall back)."""
        body = dict(model=self.model, state=str(state)[:1500], questions=questions, keep_alive='30m')
        started = time.perf_counter()
        try:
            if self.post is not None:
                data = self.post(body)
            else:
                import httpx
                response = httpx.post(self.url, json=body, timeout=self.timeout)
                response.raise_for_status()
                data = response.json()
            answers = data['answers']
            if not isinstance(answers, dict):
                raise ValueError('decision answers')
        except Exception:
            with self.lock:
                self.failures += 1
                if self.failures >= 3:
                    # Three failures in a row: rest for a minute instead of failing every line.
                    self.disabled_until = time.monotonic() + 60
                    self.failures = 0
            raise
        with self.lock:
            self.failures = 0
            self.calls += 1
            self.last_ms = round((time.perf_counter() - started) * 1000, 1)
        return answers

    def choose(self, state, instructions, criteria):
        """``{label: probability}`` for one choice question."""
        answer = self.ask(state, dict(q=dict(type='choice', instructions=instructions, criteria=criteria)))['q']
        probabilities = answer.get('probabilities') or {answer['choice']: 1.0}
        return {label: float(value) for label, value in probabilities.items() if label in criteria}

    def screen(self, text):
        """(spam, worth): two yes-probabilities for one comment."""
        answers = self.ask(text, dict(spam=dict(type='noul', instructions=SPAM_QUESTION),
                                      worth=dict(type='noul', instructions=WORTH_QUESTION)))
        return float(answers['spam']['noul']), float(answers['worth']['noul'])

    def unload(self, timeout=15):
        """Ask Ollama to drop the model from memory now (``keep_alive: 0``)."""
        import httpx
        base = self.url.rsplit('/v1/', 1)[0]
        httpx.post(base + '/api/generate', json=dict(model=self.model, keep_alive=0),
                   timeout=timeout).raise_for_status()

    def warm(self, timeout=90):
        """Load the model once (the first request takes ~20 s); True when it answered."""
        saved, self.timeout = self.timeout, timeout
        try:
            self.screen('xin chào')
            return True
        except Exception:
            return False
        finally:
            self.timeout = saved
            self.failures = 0
            self.disabled_until = 0.0

    @staticmethod
    def installed(client, model):
        """True when ``model`` is in the local Ollama list (``client.list()``)."""
        try:
            listing = client.list()
            models = listing.get('models', []) if isinstance(listing, dict) else getattr(listing, 'models', [])
            names = {(m.get('model') or m.get('name')) if isinstance(m, dict) else getattr(m, 'model', '')
                     for m in models}
        except Exception:
            return False
        wanted = model if ':' in model else model + ':latest'
        return wanted in names or model in names


def generic_cue(emotion):
    return dict(id=None, name=GENERIC_CUE, emotion=emotion)


class PendingCue:
    """The cue of one line. Call it (``speak`` does, when the audio starts) to get the cue dict."""

    def __init__(self, chooser, rows, emotion, fallback, future=None, fallback_source='rule'):
        self.chooser, self.rows, self.emotion = chooser, rows, emotion
        self.fallback, self.future = fallback, future
        self.fallback_source = fallback_source  # 'keyword' (M9.2) or 'rule'
        self.cue = None
        self.source = None
        self.lock = threading.Lock()

    def __call__(self):
        with self.lock:
            if self.cue is None:
                self.cue = self._resolve()
            return self.cue

    def _resolve(self):
        row, self.source = self.fallback, self.fallback_source if self.fallback is not None else 'generic'
        if self.future is not None:
            try:
                picked = self.future.result(timeout=self.chooser.grace)
            except Exception:
                picked = False  # late or failed: the rule pick stands
                self.future.cancel()
            if picked is not False:
                row, self.source = picked, 'model'
        self.chooser.commit(row)
        return generic_cue(self.emotion) if row is None else dict(row, emotion=self.emotion)


class ActionChooser:
    """Varied motions for LIVE lines from the action list. ``settings`` is an ``ActionSettings``
    or a callable returning one (it may change while the app runs)."""

    def __init__(self, settings, decider=None, window=3, grace=0.08, seed=None):
        self.settings = settings
        self.decider = decider
        self.window = window  # motions of the last ``window`` lines are not chosen again
        self.grace = grace    # seconds the cue may still wait for the model when audio starts
        self.recent = deque(maxlen=12)
        self.uses = Counter()
        self.lock = threading.Lock()
        self.random = random.Random(seed)
        self.pool = None

    def candidates(self):
        settings = self.settings() if callable(self.settings) else self.settings
        if settings is None:
            return []
        rows = [row for row in settings.snapshot() if row.get('enabled') and row.get('id')]
        # Deleted files never play: ``file`` checks the row is enabled and its VRMA exists.
        return [row for row in rows if settings.file(row['id'])]

    def rotate(self, rows):
        """``rows`` minus the motions of the last ``window`` lines; the window shrinks when that
        leaves nothing. Empty only when the one row left was the last motion played."""
        with self.lock:
            recent = [item for item in list(self.recent)[-self.window:] if item]
        for size in range(len(recent), 0, -1):
            left = [row for row in rows if row['id'] not in recent[-size:]]
            if left:
                return left
        return [] if recent else list(rows)

    def fresh(self, rows):
        return self.rotate(rows) or rows  # a single motion may play twice

    def keyword_pick(self, rows, text, emotion='neutral', kind='comment'):
        """M9.2: a motion whose name matches what the line says (no model); None without a hit."""
        hits = intent_rows(rows, text, emotion, kind)
        left = self.rotate(hits)
        if not left:
            return None
        with self.lock:
            least = min(self.uses[row['id']] for row in left)
            return self.random.choice([row for row in left if self.uses[row['id']] == least])

    def rule_pick(self, rows, emotion):
        """Motions tagged with the line's emotion, then motions tagged neutral (any mood), each
        outside the last ``window`` lines; the window shrinks before a motion of another mood
        is used, and that only to avoid playing the same motion twice in a row."""
        if not rows:
            return None
        same = [row for row in rows if row.get('emotion', 'neutral') == emotion]
        plain = [row for row in rows if row.get('emotion', 'neutral') == 'neutral' and row not in same]
        with self.lock:
            recent = [item for item in list(self.recent)[-self.window:] if item]
        matched = None
        for size in range(len(recent), 0, -1):
            for tier in (same, plain):
                left = [row for row in tier if row['id'] not in recent[-size:]]
                if left:
                    matched = left
                    break
            if matched:
                break
        if not recent:
            matched = same or plain or rows
        matched = matched or self.fresh(rows)
        with self.lock:
            least = min(self.uses[row['id']] for row in matched)
            ties = [row for row in matched if self.uses[row['id']] == least]
            return self.random.choice(ties)

    def named(self, rows, name):
        """The row called ``name`` that may play now: not the motion just played (unless it is
        the only one). ``'neutral'`` returns False (the model chose no motion); None: no hit."""
        key = fold(name)
        if key == 'neutral':
            return False
        row = next((r for r in rows if fold(r['name']) == key), None)
        if row is None:
            return None
        with self.lock:
            last = self.recent[-1] if self.recent else None
        return None if row['id'] == last and len(rows) > 1 else row

    def start(self, text, emotion='neutral', kind='comment', move='answer', motion=None):
        """Begin choosing for one line; never blocks. Returns a ``PendingCue``.
        ``motion``: the name the chat model picked (M9.3); it wins over every other choice."""
        rows = self.candidates()
        if not rows:
            return PendingCue(self, [], emotion, None)
        if motion:
            picked = self.named(rows, motion)
            if picked is False:
                return PendingCue(self, rows, emotion, None, fallback_source='llm')  # no motion: generic cue
            if picked is not None:
                return PendingCue(self, rows, emotion, picked, None, 'llm')
        fresh = self.fresh(rows)
        future = None
        if self.decider is not None and self.decider.healthy() and text.strip():
            with self.lock:
                if self.pool is None:
                    self.pool = ThreadPoolExecutor(1, thread_name_prefix='live-action')
                pool = self.pool
            future = pool.submit(self._decide, text, emotion, kind, move, fresh)
        fallback, how = self.keyword_pick(rows, text, emotion, kind), 'keyword'
        if fallback is None:
            fallback, how = self.rule_pick(rows, emotion), 'rule'
        return PendingCue(self, fresh, emotion, fallback, future, how)

    def _decide(self, text, emotion, kind, move, rows):
        labels = {f'm{index}': row for index, row in enumerate(rows)}
        criteria = {label: row['name'] for label, row in labels.items()}
        criteria[NONE_LABEL] = NONE_TEXT
        state = (f'Cảm xúc: {emotion}. Lượt: {KIND_TEXT.get(kind, kind)}, {MOVE_TEXT.get(move, move)}. '
                 f'Lời VTuber đang nói trên livestream: {text[:400]}')
        scores = self.decider.choose(state, ACTION_QUESTION, criteria)
        for label, row in labels.items():
            if row.get('emotion', 'neutral') == emotion != 'neutral':
                scores[label] = scores.get(label, 0) + .1  # the operator tagged this motion for the mood
        with self.lock:
            last = self.recent[-1] if self.recent else 'start'
        if last is None or scores.get(NONE_LABEL, 0) < .5:
            scores.pop(NONE_LABEL, None)  # standing still: only when clearly best, never twice in a row
        if not scores:
            raise ValueError('no decision')
        best = max(scores, key=scores.get)
        return None if best == NONE_LABEL else labels[best]

    def commit(self, row):
        with self.lock:
            self.recent.append(row['id'] if row else None)
            if row:
                self.uses[row['id']] += 1

    def close(self):
        with self.lock:
            pool, self.pool = self.pool, None
        if pool is not None:
            pool.shutdown(wait=False, cancel_futures=True)


# Comment screening ---------------------------------------------------------------------

_LETTER_OR_DIGIT = re.compile(r'[^\W_]', re.U)
# Follow/like-for-like begging that the decision model tends to let through.
# Viewers call the streamer anh/chị/em ("mình mới follow chị nè"), so only "follow me / back" counts.
_PROMO = re.compile(r'\b(?:follow|fl|flw|theo dõi|kết bạn|kb)\s+(?:mình|tui|tớ|lại|chéo|nhau)\b|'
                    r'\b(?:fl|follow|tương tác|tt|like|tim)\s+chéo\b|\bsub\s+chéo\b|\bib\s+(?:mình|em|tui)\b', re.I)


def noise_reason(text):
    """Why a comment is not worth an answer without a model: '' when it may be."""
    letters = [char for char in unicodedata.normalize('NFC', text) if _LETTER_OR_DIGIT.match(char)]
    if not letters:
        return 'emoji_only'  # icons, emoji, stickers' text, punctuation
    if all(char.isdigit() for char in letters):
        return 'number_only'
    folded = ''.join(letters).casefold()
    if len(folded) >= 4 and len(set(folded)) == 1:
        return 'repeated'  # "aaaaaa", "hhhhh"
    if _PROMO.search(text):
        return 'promo'     # "follow mình đi", "tương tác chéo nha"
    return ''


# M9.2: choices without the decision model --------------------------------------------------

def fold(text):
    """Lower case without Vietnamese accents ("Vẩy tay" -> "vay tay")."""
    text = unicodedata.normalize('NFD', str(text).casefold().replace('đ', 'd'))
    return ' '.join(''.join(c for c in text if unicodedata.category(c) != 'Mn').split())


# What a line says (accented: lines are the model's own Vietnamese) -> words of action names
# (folded) that fit it. The operator names the motions freely, so several spellings are listed.
INTENTS = {
    'greet': (r'\b(?:chào|xin chào|hello|hi|hey|welcome|tạm biệt|bye|hẹn gặp lại)\b',
              ('wave', 'vay', 'chao', 'hello', 'bye')),
    'thanks': (r'\b(?:cảm ơn|cám ơn|thank|thanks)\b', ('cui', 'bow', 'tim', 'heart', 'cam on')),
    'surprise': (r'\b(?:ủa|thật á|thật hả|thật sao|trời ơi|trời đất|wow|oa|bất ngờ|không thể tin)\b',
                 ('bat ngo', 'ngac nhien', 'surprise', 'shock', 'wow')),
    'laugh': (r'\b(?:ha(?:ha)+|he(?:he)+|hi(?:hi)+|vui quá|vui ghê|yay|tuyệt vời|tuyệt quá|đỉnh quá|hay quá)\b',
              ('happy', 'dance', 'nhay', 'hao huc', 'vui', 'clap', 'vo tay')),
    'excited': (r'\b(?:cùng chơi|chơi không|bắt đầu|let\'?s go|lên nào|quẩy|háo hức|hóng)\b',
                ('hao huc', 'excited', 'nhay', 'dance')),
    'sad': (r'\b(?:buồn|tiếc|huhu|hic|thất vọng|xin lỗi|tội nghiệp|khổ ghê)\b',
            ('buon', 'tuyet vong', 'sad', 'khoc', 'cry', 'cui')),
    'think': (r'(?:\bhmm+|\bừm+|để mình nghĩ|nghĩ xem|không biết nữa|khó ghê|khó nói)',
              ('nghi', 'think', 'nhin cho khac')),
    'shy': (r'\b(?:ngại|xấu hổ|mắc cỡ|ngượng)\b', ('ngai', 'shy', 'nhin cho khac')),
    'tired': (r'\b(?:mệt|buồn ngủ|vươn vai|duỗi|ngáp)\b', ('vuon', 'stretch')),
    'rps': (r'\b(?:oẳn tù tì|kéo búa bao)\b', ('keo bua bao',)),
    'cool': (r'\b(?:ngầu|cool|pro|chất)\b', ('ngau', 'tao dang', 'pose', 'cool')),
    'shoot': (r'\b(?:bắn|bang|pằng|pew)\b', ('ban', 'bang')),
}
_INTENT_RE = {name: re.compile(pattern, re.I) for name, (pattern, _) in INTENTS.items()}
KIND_INTENT = dict(join='greet', thanks='thanks', gift='thanks')
EMOTION_INTENT = dict(surprised='surprise', sad='sad', happy='laugh')


def intents_of(text, emotion='neutral', kind='comment'):
    """Intents a line shows: its words first, then the turn kind, then its emotion."""
    line = unicodedata.normalize('NFC', str(text)).casefold()
    found = [name for name, pattern in _INTENT_RE.items() if pattern.search(line)]
    if not found and KIND_INTENT.get(kind):
        found = [KIND_INTENT[kind]]
    if not found and EMOTION_INTENT.get(emotion):
        found = [EMOTION_INTENT[emotion]]
    return found


def intent_rows(rows, text, emotion='neutral', kind='comment'):
    """Rows whose (folded) name holds a word of the line's first intent that has any."""
    names = {row['id']: ' ' + fold(row['name']) + ' ' for row in rows}
    for intent in intents_of(text, emotion, kind):
        words = INTENTS[intent][1]
        hits = [row for row in rows if any(' ' + word in names[row['id']] for word in words)]
        if hits:
            return hits
    return []


# Questions typed without "?" (viewers often skip accents and punctuation), on folded text.
_QUESTION = re.compile(r'\b(?:gi|sao|nao|bao nhieu|ai|dau|khi nao|the nao|chua|khong|ko|hok|hem|nhi|ha)$|'
                       r'\b(?:co .{1,40} khong|tai sao|vi sao|lam sao|o dau|la gi)\b')


def rule_worth(text):
    """0..1: how worth an answer a comment looks, without a model. It only adds what
    ``LiveDirector.pick`` does not already score ("?", the character's name, freshness):
    questions typed without "?", some content, a greeting, and mostly-icon comments."""
    folded = fold(text)
    letters = sum(char.isalpha() for char in folded)
    symbols = sum(not (char.isalnum() or char.isspace()) for char in str(text))
    worth = .5
    if '?' not in text and _QUESTION.search(folded.rstrip(' .!~')):
        worth += .3
    if letters >= 15:
        worth += .1
    elif letters <= 3:
        worth -= .2
    if re.match(r'^(?:hi|hello|hey|chao|xin chao)\b', folded):
        worth += .1  # a greeting deserves a short hello
    if symbols > letters:
        worth -= .15  # mostly icons
    return round(max(0., min(1., worth)), 3)


class CommentScreen:
    """Asks the decision model about queued comments on one background thread.

    ``submit(row, done)`` returns at once; ``done(row, spam, worth)`` is called on the worker
    thread (the caller takes its own lock). Failures call nothing: the comment stays.
    """

    SPAM = .85   # spam probability above which a comment is skipped ...
    WORTH = .5   # ... unless the model also finds it worth an answer
    by = 'model'
    drops = True

    def __init__(self, decider):
        self.decider = decider
        self.pool = ThreadPoolExecutor(1, thread_name_prefix='live-screen')

    def submit(self, row, done):
        if not self.decider.healthy():
            return None
        text = row['comment']

        def run():
            try:
                spam, worth = self.decider.screen(text)
            except Exception:
                done(row, None, None)
                return
            done(row, spam, worth)
        return self.pool.submit(run)

    @classmethod
    def is_spam(cls, spam, worth):
        return spam is not None and spam >= cls.SPAM and (worth or 0) < cls.WORTH

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)


SCREEN_MODEL_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'data', 'comment-screen.json')


def _sigmoid(value):
    import math
    return 1 / (1 + math.exp(-max(-40.0, min(40.0, value))))


class ScreenModel:
    """M10: two logistic regressions on the comment's embedding (``bge-m3``), trained by
    ``tools/train_comment_screen.py`` from the decision model's own answers. Replaces d3 for
    comment screening at < 1 ms per comment and no extra VRAM."""

    def __init__(self, model, spam, worth, meta=None):
        import numpy as np
        self.model = model
        self.spam = (np.asarray(spam['w'], dtype=np.float32), float(spam['b']))
        self.worth = (np.asarray(worth['w'], dtype=np.float32), float(worth['b']))
        if self.spam[0].shape != self.worth[0].shape or self.spam[0].ndim != 1:
            raise ValueError('screen model weights')
        self.meta = meta or {}

    @classmethod
    def load(cls, path=SCREEN_MODEL_PATH):
        """The saved model, or None when there is none (or it is unreadable)."""
        import json
        try:
            with open(path, encoding='utf-8') as source:
                data = json.load(source)
            return cls(data['model'], data['spam'], data['worth'],
                       {key: data.get(key) for key in ('trained_at', 'samples', 'scores')})
        except (OSError, ValueError, KeyError, TypeError):
            return None

    def predict(self, vector):
        """(spam, worth) probabilities for one unit vector."""
        import numpy as np
        vector = np.asarray(vector, dtype=np.float32).reshape(-1)
        if vector.shape != self.spam[0].shape:
            raise ValueError('vector size')
        return (_sigmoid(float(vector @ self.spam[0]) + self.spam[1]),
                _sigmoid(float(vector @ self.worth[0]) + self.worth[1]))


class EmbedScreen:
    """M10: ``CommentScreen`` without a decision model. The comment's vector is already being
    made when it is queued (recall prefetch); this waits at most ``wait`` s for it, then scores
    it with ``ScreenModel``. Same ``submit(row, done)`` contract; failures report (None, None).

    It never drops a comment (``drops``): in cross-validation its "worth" followed d3 well but
    its skip decisions did not, and a dropped viewer costs more than a low-ranked spam line.
    ``noise_reason`` still drops icon-only, number-only, repeated and follow-begging comments."""

    by = 'embed'
    drops = False

    def __init__(self, embedder, model, wait=.4):
        self.embedder, self.model, self.wait = embedder, model, wait
        self.pool = ThreadPoolExecutor(1, thread_name_prefix='live-screen-embed')
        self.calls = 0
        self.last_ms = None

    def healthy(self):
        return self.embedder.available

    def submit(self, row, done):
        if not self.healthy():
            return None
        text = row['comment']

        def run():
            started = time.perf_counter()
            try:
                vector = self.embedder.wait(text, self.wait)
                if vector is None:
                    raise ValueError('no vector')
                spam, worth = self.model.predict(vector)
            except Exception:
                done(row, None, None)
                return
            self.calls += 1
            self.last_ms = round((time.perf_counter() - started) * 1000, 1)
            done(row, spam, worth)
        return self.pool.submit(run)

    def close(self):
        self.pool.shutdown(wait=False, cancel_futures=True)


class Brain:
    """M9.2: the decision-model switch, applied while the app runs.

    ``sync(enabled, model)`` returns at once; a worker thread then either loads and warms the
    model and attaches it (motions + comment screening), or detaches it and unloads it from
    Ollama to free its memory. While it loads, or when it is off/missing, the keyword and rule
    choices are used. ``attach(screen)`` gives LiveComments its CommentScreen (or None).
    """

    def __init__(self, chooser, client=None, factory=Decider, attach=None, notify=None):
        self.chooser, self.client, self.factory = chooser, client, factory
        self.attach = attach or (lambda screen: None)
        self.notify = notify or (lambda text: None)
        self.lock = threading.Lock()
        self.apply_lock = threading.Lock()  # one switch at a time, in order
        self.generation = 0
        self.enabled, self.model, self.state = False, '', 'off'
        self.decider = self.screen = None

    def sync(self, enabled, model, wait=False):
        enabled, model = bool(enabled), str(model or '').strip()
        with self.lock:
            if (enabled, model) == (self.enabled, self.model) and self.state not in ('error', 'missing'):
                return None
            self.generation += 1
            generation = self.generation
            self.enabled, self.model = enabled, model
            self.state = 'loading' if enabled and model else 'off'
        worker = threading.Thread(target=self._apply, args=(generation, enabled and bool(model), model),
                                  daemon=True, name='live-brain')
        worker.start()
        if wait:
            worker.join()
        return worker

    def _current(self, generation):
        with self.lock:
            return generation == self.generation

    def _set_state(self, generation, state):
        with self.lock:
            if generation == self.generation:
                self.state = state

    def _names(self, method):
        try:
            listing = getattr(self.client, method)()
            models = listing.get('models', []) if isinstance(listing, dict) else getattr(listing, 'models', [])
            return {(m.get('model') or m.get('name')) if isinstance(m, dict) else getattr(m, 'model', '')
                    for m in models}
        except Exception:
            return set()

    def _loaded(self, model):
        names = self._names('ps')
        return model in names or (':' not in model and model + ':latest' in names)

    def _detach(self):
        with self.lock:
            decider, screen = self.decider, self.screen
            self.decider = self.screen = None
        self.chooser.decider = None
        self.attach(None)          # LiveComments stops submitting before the pool closes
        if screen is not None:
            screen.close()
        return decider

    def _unload(self, model):
        if not model or self.client is None or not self._loaded(model):
            return  # never load a model just to unload it
        try:
            self.factory(model).unload()
        except Exception:
            pass

    def _apply(self, generation, enabled, model):
        with self.apply_lock:
            if not self._current(generation):
                return
            old = self._detach()
            if old is not None and (not enabled or old.model != model):
                self._unload(old.model)
            if not enabled:
                if old is None or old.model != model:
                    self._unload(model)  # a copy left loaded by an earlier run
                self._set_state(generation, 'off')
                return
            if self.client is not None and not Decider.installed(self.client, model):
                self._set_state(generation, 'missing')
                self.notify(f'Chưa có model quyết định {model} trong Ollama: chọn động tác theo từ khóa, '
                            'lọc bình luận bằng quy tắc.')
                return
            decider = self.factory(model)
            if not decider.warm() or not self._current(generation):
                self._set_state(generation, 'error')
                if self._current(generation):
                    self.notify(f'Không nạp được model quyết định {model}: tạm dùng quy tắc.')
                return
            with self.lock:
                if generation != self.generation:
                    return
                self.decider, self.screen, self.state = decider, CommentScreen(decider), 'ready'
                screen = self.screen
            self.chooser.decider = decider
            self.attach(screen)

    def snapshot(self):
        with self.lock:
            decider = self.decider
            return dict(enabled=self.enabled, model=self.model, state=self.state,
                        calls=decider.calls if decider else 0, last_ms=decider.last_ms if decider else None)

    def close(self):
        self._detach()
