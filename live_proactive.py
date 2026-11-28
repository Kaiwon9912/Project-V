"""Proactive LIVE behaviour: never leave the room silent, without repeating itself.

- ``SilenceGuard`` timings live in ``LiveDirector``; this module chooses *what* to say.
- ``ProactivePlanner`` picks one of 18 content kinds by how long the room has been quiet
  (four of them, from M8.6, retell something remembered; two tell and ask about the
  operator's topic, settings ``live_topic``).
- ``RoomStats`` derives the room tempo from viewer counts and comment rate.
- ``PollWindow`` / ``QuizWindow`` run small chat games that need no operator.
- ``TopicPolicy`` routes sensitive topics to fixed lines instead of the LLM.
- ``CachingVoice`` keeps synthesized filler audio so a filler starts instantly.
"""
from collections import Counter, deque
from datetime import datetime
import re
import threading
import time
import uuid

from conversation import normalized

# kind: (cooldown seconds, invites a reply)
KINDS = {
    'thread_extend': (0, False),
    'callback': (120, True),
    'room_question': (60, True),
    'this_or_that': (240, True),
    'quiz': (300, True),
    'story': (120, False),  # M14: a serial; the next episode may come 2 minutes later
    'persona_bit': (180, False),
    'time_hook': (900, True),
    'stream_status': (300, False),
    'lurker_nudge': (300, True),
    'game_prompt': (600, True),
    'soft_cta': (600, False),
    # M8.6: lines drawn from memory, each kind at least 5 minutes apart. Only offered when the
    # director has a candidate (long-term memory on), so an empty store never picks them.
    'lore': (300, False),          # the character tells something about itself (scope self)
    'past_live': (300, True),      # recalls a past LIVE (scope episode)
    'open_loop': (300, False),     # comes back to a promise or open question
    'running_joke': (300, False),  # reuses the room's shared joke, at most twice a session
    # The operator's topic (settings live_topic): a short story about it, then a question about it.
    # Only offered while a topic is set; with one, most quiet-room lines are about it.
    'topic_open': (0, False),       # starts a new thread (a short story) about the topic
    'topic_continue': (0, False),   # goes on with that thread while nobody comments
    'topic_question': (60, True),   # asks the room about the thread
}
TOPIC_KINDS = ('topic_open', 'topic_continue', 'topic_question')
TOPIC_THREAD_LINES = 6       # a thread runs this many lines, then a new one opens on another angle
TOPIC_QUESTION_AT = (2, 4)   # thread lines (counted from 0) that ask the room, when a question is allowed
# Each topic line takes the next angle, so lines about one topic do not say the same thing.
TOPIC_ANGLES = (
    'một kỷ niệm của bạn', 'một điều bất ngờ ít người biết', 'một mẹo nhỏ hữu ích', 'một lần làm hỏng buồn cười',
    'lần đầu tiên bạn biết đến nó', 'so sánh hai lựa chọn quen thuộc', 'một người bạn quen và chuyện đó',
    'nó vào buổi tối hay ngày mưa', 'lời khuyên cho người mới bắt đầu', 'điều bạn thích nhất',
    'điều bạn thấy khó nhất', 'nó ngày xưa và bây giờ', 'một nơi chốn gắn với nó', 'một món đồ gắn với nó',
    'một hiểu lầm phổ biến', 'nếu được thử một lần trong đời', 'một chuyện vui ngoài đời thường',
    'tưởng tượng mười năm nữa', 'một thói quen nhỏ liên quan', 'một câu chuyện nghe kể lại',
)
TOPIC_CONTINUE_FALLBACKS = (
    'Kể tiếp nha, chuyện về {topic} này còn một đoạn {name} thấy vui nhất nè.',
    'Mà nói thêm về {topic} chút nữa, {name} còn nhớ một chi tiết nhỏ hay lắm.',
    'Chuyện {topic} lúc nãy chưa hết đâu, đoạn sau mới bất ngờ nè.',
    'Nghĩ lại chuyện {topic} vừa kể, {name} thấy mình hồi đó ngây thơ ghê.',
    'Còn nữa nha, vụ {topic} này về sau còn có thêm một phần nữa.',
    '{name} kể tiếp chuyện {topic} nè, mọi người cứ nghe thư giãn nha.',
)
TOPIC_OPEN_FALLBACKS = (
    'Nói về {topic} nha, {name} nhớ có lần mình tìm hiểu về nó cả buổi tối mà vẫn thấy chưa đủ.',
    'Chủ đề hôm nay là {topic} đó mọi người, {name} càng nghĩ càng thấy có nhiều chuyện để kể.',
    '{name} thấy {topic} là chuyện ai cũng có một kỷ niệm riêng, của {name} thì hơi buồn cười một chút.',
    'Quay lại {topic} nè, {name} mới nhớ ra một chuyện nhỏ hồi trước mà giờ nghĩ lại vẫn thấy vui.',
    'Hôm nay {name} muốn nói thật nhiều về {topic}, vì đây là chuyện {name} tò mò từ lâu rồi.',
    'Nói tiếp chuyện {topic} nha, {name} nghĩ ai thử một lần rồi cũng sẽ có chuyện để kể.',
)
TOPIC_QUESTION_FALLBACKS = (
    'Mọi người nghĩ sao về {topic}? Chat cho {name} biết với.',
    'Có ai ở đây từng trải nghiệm {topic} chưa? Kể {name} nghe đi.',
    'Nói tới {topic} thì điều đầu tiên mọi người nghĩ tới là gì?',
    'Mọi người thích hay không thích {topic}? Gõ một chữ thôi cũng được nha.',
    'Về {topic}, có mẹo nào hay mà mọi người muốn chia sẻ không?',
    'Lần gần nhất mọi người nghĩ về {topic} là khi nào vậy?',
    'Nếu phải chấm điểm {topic} từ một đến mười thì mọi người cho mấy điểm?',
    'Có ai có kỷ niệm vui với {topic} không, chat cho {name} đọc với.',
)
MEMORY_KINDS = ('lore', 'past_live', 'open_loop', 'running_joke')
JOKE_LIMIT = 2  # a running joke at most twice per session; other memories once

# Lines that invite an answer are spaced out: never two in a row, and not within INVITE_GAP seconds.
INVITE_GAP = 75
THREAD_EXTEND_RECENT = 4  # thread_extend may not repeat inside the last N proactive lines

TIER_WEIGHTS = {
    # M14: stories weigh more in a quiet room; they replace the stream of join greetings.
    1: dict(thread_extend=1, persona_bit=3, story=3, callback=1, room_question=1, stream_status=1,
            lore=2, open_loop=2),
    2: dict(persona_bit=3, story=4, room_question=3, this_or_that=2, callback=1, time_hook=1, lurker_nudge=1,
            lore=2, past_live=2, open_loop=2, running_joke=1),
    3: dict(story=4, quiz=3, this_or_that=2, persona_bit=2, game_prompt=1, room_question=1, stream_status=1,
            lore=2, past_live=2, running_joke=1),
    4: dict(story=4, persona_bit=3, stream_status=2, quiz=1, soft_cta=1, lurker_nudge=1,
            lore=2, past_live=2, running_joke=1),
}

WEEKDAYS = ('thứ Hai', 'thứ Ba', 'thứ Tư', 'thứ Năm', 'thứ Sáu', 'thứ Bảy', 'Chủ nhật')


def quiet_tier(quiet_s, viewers=None):
    if viewers == 0 or quiet_s >= 180:
        return 4
    if quiet_s >= 90:
        return 3
    if quiet_s >= 30:
        return 2
    return 1


def plain(text):
    return ' '.join(re.findall(r'\w+', normalized(text or '').replace('đ', 'd')))


class RoomStats:
    """Viewer count, likes and comment rate → tempo EMPTY / QUIET / NORMAL / BUSY."""
    LIKE_MILESTONES = (1000, 5000, 10000, 20000, 50000, 100000)

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.reset()

    def reset(self):
        self.viewers = None
        self.peak = 0
        self.likes = 0
        self.likes_announced = 0
        self.comments = deque(maxlen=500)
        self.joins = deque(maxlen=200)
        self.viewer_history = deque(maxlen=120)
        self.started = self.clock()
        self.last_comment = None
        self.surge_at = float('-inf')

    def comment(self, now=None):
        now = self.clock() if now is None else now
        self.comments.append(now)
        self.last_comment = now

    def join(self, now=None):
        self.joins.append(self.clock() if now is None else now)

    def set_viewers(self, count, now=None):
        if not isinstance(count, int) or count < 0:
            return
        now = self.clock() if now is None else now
        self.viewers = count
        self.peak = max(self.peak, count)
        self.viewer_history.append((now, count))

    def set_likes(self, total):
        if isinstance(total, int) and total > self.likes:
            self.likes = total

    def like_milestone(self):
        """Return a newly passed milestone once, else None."""
        passed = [m for m in self.LIKE_MILESTONES if self.likes >= m > self.likes_announced]
        if not passed:
            return None
        self.likes_announced = passed[-1]
        return passed[-1]

    def per_minute(self, now=None):
        now = self.clock() if now is None else now
        return sum(1 for at in self.comments if now - at <= 60)

    def quiet_s(self, now=None):
        now = self.clock() if now is None else now
        return now - (self.last_comment if self.last_comment is not None else self.started)

    def surge(self, now=None):
        """True once per minute when joins spike or viewers grow by half."""
        now = self.clock() if now is None else now
        if now - self.surge_at < 60:
            return False
        joins = sum(1 for at in self.joins if now - at <= 10)
        old = [count for at, count in self.viewer_history if now - at >= 50 and now - at <= 70]
        grew = bool(old and self.viewers and old[-1] >= 4 and self.viewers >= old[-1] * 1.5)
        if joins >= 5 or grew:
            self.surge_at = now
            return True
        return False

    def tempo(self, pending=0, now=None):
        now = self.clock() if now is None else now
        rate = self.per_minute(now)
        if pending >= 6 or rate > 6:
            return 'BUSY'
        if self.viewers == 0 and self.quiet_s(now) >= 60:
            return 'EMPTY'
        if self.quiet_s(now) >= 30:
            return 'QUIET'
        return 'NORMAL'

    def snapshot(self, pending=0):
        now = self.clock()
        return dict(viewers=self.viewers, peak=self.peak, likes=self.likes,
                    per_minute=self.per_minute(now), quiet_s=round(self.quiet_s(now), 1),
                    tempo=self.tempo(pending, now), live_s=round(now - self.started))


class PollWindow:
    """Viewers type 1 or 2 (or the option word). One ballot per viewer, last one counts."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.active = None
        self.result = None

    def open(self, question, options, duration=20):
        self.active = dict(question=question, options=list(options), until=self.clock() + duration,
                           ballots={})
        self.result = None

    def offer(self, actor, text):
        if self.active is None or not actor or not isinstance(text, str) or len(text) > 24:
            return False
        value = plain(text)
        choice = {'1': 0, '2': 1}.get(value)
        if choice is None:
            for index, option in enumerate(self.active['options']):
                if value == plain(option):
                    choice = index
        if choice is None:
            return False
        if self.clock() < self.active['until']:
            self.active['ballots'][actor] = choice
        return True

    def close_due(self):
        """Close and return the result when the window has ended, else None."""
        if self.active is None or self.clock() < self.active['until']:
            return None
        counts = Counter(self.active['ballots'].values())
        poll = self.active
        self.active = None
        self.result = dict(question=poll['question'], options=poll['options'],
                           votes=[counts.get(0, 0), counts.get(1, 0)])
        return self.result

    def snapshot(self):
        if self.active is None:
            return None
        counts = Counter(self.active['ballots'].values())
        return dict(question=self.active['question'], options=self.active['options'],
                    votes=[counts.get(0, 0), counts.get(1, 0)],
                    remaining_s=max(0, round(self.active['until'] - self.clock(), 1)))


class QuizWindow:
    """A riddle is open; the first viewer whose message contains an answer wins."""

    def __init__(self, clock=time.monotonic):
        self.clock = clock
        self.active = None

    def open(self, question, answers, duration=45):
        self.active = dict(question=question, answers=[plain(a) for a in answers if plain(a)],
                           display=answers[0], until=self.clock() + duration, guesses=0, winner=None)

    def offer(self, viewer, text):
        """Consume short guesses while open. Return True when consumed."""
        if self.active is None or self.active['winner'] or not isinstance(text, str):
            return False
        value = f' {plain(text)} '
        if any(f' {answer} ' in value for answer in self.active['answers']):
            self.active['winner'] = viewer
            self.active['guesses'] += 1
            return True
        if len(text) <= 30 and self.clock() < self.active['until']:
            self.active['guesses'] += 1
            return True
        return False

    def close_due(self):
        if self.active is None:
            return None
        if not self.active['winner'] and self.clock() < self.active['until']:
            return None
        quiz, self.active = self.active, None
        return dict(question=quiz['question'], answer=quiz['display'], winner=quiz['winner'],
                    guesses=quiz['guesses'])

    def snapshot(self):
        if self.active is None:
            return None
        return dict(question=self.active['question'], guesses=self.active['guesses'],
                    remaining_s=max(0, round(self.active['until'] - self.clock(), 1)))


class ProactivePlanner:
    """Choose the next AI-initiated line. ``peek`` is stable so it can be generated ahead."""
    POCKET_TTL = 60

    def __init__(self, content, clock=time.monotonic, now=datetime.now):
        self.content = content
        self.clock = clock
        self.wallclock = now
        self.reset()

    def reset(self):
        self.last_used = {}
        self.history = deque(maxlen=12)
        self.used = {name: deque(maxlen=200) for name in ('topics', 'quiz', 'polls', 'persona')}
        self.story = None  # dict(title, episodes, episode): a copy, the bank drops a story once begun
        self.thread = None  # the operator-topic thread: dict(topic, angle, lines, said, interrupted)
        self.topic_threads = 0
        self.opening = None  # index into content 'openings', chosen once per session
        self.opened = False
        self.peeked = None
        self.last_invite_at = float('-inf')
        self.memory_used = Counter()  # (source, id) of memories told this session
        self.topic_lines = Counter()  # kind -> topic lines spoken this session (angle and fallback rotation)
        self.angle_order = None

    def memory_candidate(self, kind, ctx):
        """The director's candidate for a memory kind. The director already leaves out what was
        told this session (``memory_used``: once, a running joke ``JOKE_LIMIT`` times)."""
        return (ctx.get('memory') or {}).get(kind)

    def _available(self, kind, ctx, now):
        cooldown, invite = KINDS[kind]
        if now - self.last_used.get(kind, float('-inf')) < cooldown:
            return False
        if self.history and self.history[-1] == kind and kind not in ('story', 'topic_continue'):
            return False
        if kind == 'story' and not self._story_left():
            return False
        if invite and (ctx.get('may_ask') is False or now - self.last_invite_at < INVITE_GAP
                       or (self.history and KINDS.get(self.history[-1], (0, False))[1])):
            return False
        if kind == 'thread_extend' and (not ctx.get('topic')
                                        or 'thread_extend' in list(self.history)[-THREAD_EXTEND_RECENT:]):
            return False
        if kind == 'callback' and not ctx.get('callback'):
            return False
        if kind in MEMORY_KINDS and self.memory_candidate(kind, ctx) is None:
            return False
        if kind in TOPIC_KINDS and not ctx.get('live_topic'):
            return False
        if kind in ('topic_continue', 'topic_question') and self._topic_kind(ctx, now, plain=True) == 'topic_open':
            return False
        if kind in ('this_or_that', 'quiz') and ctx.get('game_open'):
            return False
        if kind == 'game_prompt' and not ctx.get('game_idle'):
            return False
        if kind in ('lurker_nudge', 'stream_status') and not ctx.get('viewers'):
            return False
        return True

    def _story_left(self):
        if self.story is not None and self.story['episode'] < len(self.story['episodes']):
            return True
        return bool(self.content.get('stories'))

    def _topic_kind(self, ctx, now, plain=False):
        """With an operator topic the quiet room stays on it: open a thread, go on with it while
        nobody comments, ask the room now and then, and open a new thread after a few lines."""
        thread = self.thread
        if thread is None or thread['topic'] != ctx.get('live_topic') or thread['lines'] >= TOPIC_THREAD_LINES:
            return 'topic_open'
        if not plain and thread['lines'] in TOPIC_QUESTION_AT and self._available('topic_question', ctx, now):
            return 'topic_question'
        return 'topic_continue'

    def comment_heard(self):
        """A comment was answered: the next topic line comes back to the thread left open."""
        if self.thread is not None:
            self.thread['interrupted'] = True

    def _choose(self, tier, ctx, now):
        if ctx.get('live_topic'):
            return self._topic_kind(ctx, now)
        weights = TIER_WEIGHTS[tier]
        options = [(kind, weight) for kind, weight in weights.items() if self._available(kind, ctx, now)]
        if not options:
            # Widen to every tier before giving up; story and persona_bit never run dry.
            options = [(kind, 1) for kind in KINDS if self._available(kind, ctx, now)]
        if not options:
            # Everything is cooling down (a quiet room talks every few seconds): rotate among the
            # lines that never invite an answer instead of repeating the last kind.
            last = self.history[-1] if self.history else None
            recent = list(self.history)[-THREAD_EXTEND_RECENT:]
            pool = [kind for kind in ('story', 'persona_bit', 'stream_status', 'thread_extend')
                    if (kind == 'story' or kind != last)
                    and (kind != 'story' or self._story_left())
                    and (kind != 'thread_extend' or (ctx.get('topic') and 'thread_extend' not in recent))
                    and (kind != 'stream_status' or ctx.get('viewers'))]
            options = [(kind, 1) for kind in pool] or [('persona_bit', 1)]
        rng = self.content.random
        total = sum(w for _, w in options)
        pick = rng.uniform(0, total)
        for kind, weight in options:
            pick -= weight
            if pick <= 0:
                return kind
        return options[-1][0]

    def _brief(self, kind, ctx, now):
        name = ctx.get('character_name') or 'Miu'
        data = {}
        fallback = None
        if kind == 'story' and not self._story_left():
            kind = 'persona_bit'  # every story was told: the bank is empty until the operator adds more
        if kind in ('topic_continue', 'topic_question') and (
                self.thread is None or self.thread['topic'] != ctx.get('live_topic')):
            kind = 'topic_open'  # nothing to go on with yet
        if kind == 'opening':
            openings = self.content.get('openings')
            if self.opening is None:
                self.opening = self.content.rotation_pick('openings')
            raw = openings[self.opening % len(openings)]
            line = raw.replace('{name}', name)
            data = dict(opening=raw)
            live_topic = ctx.get('live_topic')
            about = f' Chủ đề hôm nay là "{live_topic}": nói rõ chủ đề này.' if live_topic else ''
            text = (f'Mở màn buổi live: chào mọi người, giới thiệu bạn là {name}, một AI VTuber, nói hôm nay '
                    f'sẽ trò chuyện và chơi vài trò nhỏ, rồi mời mọi người đặt câu hỏi đầu tiên.{about} '
                    f'Dựa trên ý mở màn này nhưng nói bằng lời của bạn: "{line}" 2–3 câu.')
            fallback = line + (f' Hôm nay mình nói về {live_topic} nha!' if live_topic else '')
        elif kind == 'thread_extend':
            text = (f'Không có bình luận mới. Thêm một ý, một ví dụ hoặc một trải nghiệm cho chủ đề đang nói '
                    f'("{ctx["topic"]}"). 1–2 câu, không đặt câu hỏi.')
            fallback = f'Nói tiếp chuyện {ctx["topic"][:60]} nè, {name} vẫn còn nhiều điều muốn kể lắm.'
        elif kind == 'callback':
            pair = ctx['callback']
            who = ', '.join(pair.get('viewers') or []) or 'một bạn'
            question = pair['questions'][0] if pair['questions'] else ''
            data = dict(viewer=who)
            text = (f'Nhắc lại chuyện {who} đã nói lúc nãy ("{question}"), thêm một suy nghĩ mới của bạn '
                    f'rồi hỏi {who} hoặc cả phòng một câu ngắn. 2 câu.')
            fallback = f'{name} vẫn nhớ chuyện {who} kể lúc nãy đó nha. Mọi người có ai giống vậy không?'
        elif kind == 'room_question':
            index, item = self.content.pick('topics', self.used['topics'])
            self.used['topics'].append(index)
            data = dict(topic=item['topic'])
            text = (f'Mở chủ đề nhỏ "{item["topic"]}" bằng một câu cảm nghĩ của bạn, rồi hỏi cả phòng: '
                    f'"{item["question"]}" Mời trả lời ngắn, một từ cũng được.')
            fallback = f'Đổi gió chút nha. {item["question"]}'
        elif kind == 'this_or_that':
            index, item = self.content.pick('polls', self.used['polls'])
            self.used['polls'].append(index)
            data = dict(poll=item)
            text = (f'Mở bình chọn nhanh: "{item["q"]}" Nói rõ gõ số 1 là {item["options"][0]}, '
                    f'số 2 là {item["options"][1]}, có 20 giây. Có thể nói trước bạn nghiêng về bên nào.')
            fallback = (f'Bình chọn nhanh nè: {item["q"]} Gõ 1 nếu chọn {item["options"][0]}, '
                        f'gõ 2 nếu chọn {item["options"][1]}, có 20 giây nha!')
        elif kind == 'quiz':
            index, item = self.content.pick('quiz', self.used['quiz'])
            self.used['quiz'].append(index)
            data = dict(quiz=item)
            text = (f'Đố vui cả phòng: "{item["q"]}" Tuyệt đối không nói đáp án. Mời mọi người đoán trong '
                    'chat, ai đúng đầu tiên sẽ được khen.')
            fallback = f'Đố mọi người nè: {item["q"]} Ai đoán đúng đầu tiên thì {name} khen liền!'
        elif kind == 'story':
            if self.story is None or self.story['episode'] >= len(self.story['episodes']):
                # A story never told: one begun on LIVE is removed from the bank (stories.json).
                stories = self.content.get('stories')
                chosen = stories[self.content.random.randrange(len(stories))]
                self.story = dict(title=chosen['title'], episodes=list(chosen['episodes']), episode=0)
            story = self.story
            episode = story['episodes'][story['episode']]
            data = dict(title=story['title'], episode=story['episode'] + 1, total=len(story['episodes']))
            lead = 'Bắt đầu kể' if self.story['episode'] == 0 else 'Kể tiếp'
            text = (f'{lead} truyện "{story["title"]}" (kỳ {data["episode"]}/{data["total"]}) bằng lời của bạn, '
                    f'dựa trên ý: "{episode}". 2–3 câu, dừng ở chỗ gợi tò mò.')
            fallback = f'{lead} truyện {story["title"]} nha. {episode}'
        elif kind == 'persona_bit':
            index, fact = self.content.pick('persona', self.used['persona'])
            self.used['persona'].append(index)
            text = (f'Kể một chuyện đời thường của bạn dựa trên dữ kiện: "{fact}". 1–2 câu, tự nhiên như đang '
                    'tâm sự, không đặt câu hỏi.')
            fallback = fact
        elif kind == 'time_hook':
            moment = self.wallclock()
            text = (f'Bây giờ là {moment:%H:%M} {WEEKDAYS[moment.weekday()]}. Nói một câu hợp với thời điểm này '
                    'rồi hỏi mọi người đang làm gì.')
            fallback = f'Đã {moment:%H:%M} rồi đó, mọi người đang làm gì vậy?'
        elif kind == 'stream_status':
            minutes = max(1, round(ctx.get('live_s', 0) / 60))
            topic = ctx.get('topic') or ctx.get('live_topic') or 'đủ thứ chuyện'
            text = (f'Chào chung những người mới vào. Bạn đã live được khoảng {minutes} phút và đang nói về '
                    f'{topic}. Tóm tắt một câu cho người mới rồi mời họ chat.')
            fallback = f'Chào các bạn mới vào nha! {name} đang nói về {topic[:60]}, cứ chat thoải mái nhé.'
        elif kind == 'lurker_nudge':
            text = ('Mời những người đang xem mà chưa chat thả tim hoặc gõ một ký tự bất kỳ để chào bạn. '
                    'Nhẹ nhàng, vui vẻ, không ép.')
            fallback = f'Ai đang xem mà chưa chat thì thả một trái tim chào {name} nha!'
        elif kind == 'game_prompt':
            text = 'Rủ mọi người chơi 2048 cùng nhau: mỗi lượt cả phòng bình chọn hướng đi. Hỏi mọi người có muốn chơi không.'
            fallback = 'Có ai muốn chơi 2048 cùng mình không? Cả phòng cùng bình chọn hướng đi đó!'
        elif kind in MEMORY_KINDS:
            memory = ctx['memory'][kind]
            said = memory['text']
            data = dict(memory=memory)
            if kind == 'lore':
                text = (f'Kể một điều về chính bạn, dựa trên điều bạn từng nói: "{said}". Giữ đúng ý, không thêm '
                        'chi tiết mới, nói như đang tâm sự, 1–2 câu, không đặt câu hỏi.')
                fallback = said
            elif kind == 'past_live':
                summary = re.sub(r'^\d\d/\d\d, \d+ phút: ', '', said)
                text = (f'Nhắc một chuyện ở buổi live trước ({memory.get("when") or "lần trước"}): "{summary}". Kể lại '
                        'ngắn bằng lời của bạn rồi hỏi hôm đó có ai xem không. 2 câu, không bịa thêm.')
                fallback = f'{name} còn nhớ buổi live trước nè: {summary[:140]} Hôm đó có ai xem không ta?'
            elif kind == 'open_loop':
                text = (f'Quay lại một việc còn dở: "{said}". Nhắc lại một câu và nói khi nào bạn sẽ làm. '
                        '1–2 câu, không hứa thêm việc mới, không đặt câu hỏi.')
                fallback = f'À, {name} chưa quên đâu nha: {said}'
            else:
                text = (f'Dùng lại trò đùa chung của phòng: "{said}". Nhắc một cách tự nhiên, vui, 1–2 câu, '
                        'không giải thích lại từ đầu, không bịa chuyện vừa xảy ra trong phòng, không đặt câu hỏi.')
                fallback = f'Nhắc mới nhớ nha, {said}'
        elif kind in TOPIC_KINDS:
            live_topic = ctx.get('live_topic') or ''
            count = self.topic_lines[kind]
            if kind == 'topic_open':
                if self.angle_order is None:
                    self.angle_order = list(range(len(TOPIC_ANGLES)))
                    self.content.random.shuffle(self.angle_order)
                angle = TOPIC_ANGLES[self.angle_order[self.topic_threads % len(self.angle_order)]]
                step = 0
            else:
                angle, step = self.thread['angle'], self.thread['lines']
            said = ' '.join(self.thread['said'][-2:])[-400:] if kind != 'topic_open' else ''
            data = dict(topic=live_topic, angle=angle, step=step)
            if kind == 'topic_open':
                text = (f'Phòng đang yên, chưa có bình luận mới. Chủ đề buổi live do chủ kênh đặt là "{live_topic}". '
                        f'Tự mở đầu một câu chuyện mới về chủ đề này, theo góc: {angle}. Kể như chuyện của chính bạn, '
                        'có chi tiết cụ thể, khác hẳn những gì đã nói trước đó. 2–3 câu, dừng ở chỗ còn muốn kể '
                        'tiếp, không đặt câu hỏi.')
                pool = TOPIC_OPEN_FALLBACKS
            elif kind == 'topic_continue':
                back = ('Vừa trả lời bình luận xong, giờ quay lại câu chuyện đang kể dở. '
                        if self.thread.get('interrupted') else 'Vẫn chưa có bình luận mới. ')
                close = 'Đây là đoạn cuối: khép lại câu chuyện cho tròn. ' if step >= TOPIC_THREAD_LINES - 1 else ''
                text = (f'{back}Kể tiếp câu chuyện về "{live_topic}" (góc: {angle}). Bạn vừa nói: "{said}" '
                        f'Nói tiếp diễn biến hoặc thêm một ý mới, không lặp lại câu đã nói. {close}'
                        '2–3 câu, không đặt câu hỏi.')
                pool = TOPIC_CONTINUE_FALLBACKS
            else:
                text = (f'Chủ đề buổi live là "{live_topic}". Bạn vừa kể: "{said}" Nối từ chuyện đó, hỏi cả phòng '
                        'một câu ngắn, dễ trả lời, liên quan đúng chuyện vừa kể. Không hỏi lại câu đã hỏi. 1–2 câu.')
                pool = TOPIC_QUESTION_FALLBACKS
            fallback = pool[count % len(pool)].format(topic=live_topic[:60], name=name)
        elif kind == 'soft_cta':
            text = ('Nhắc nhẹ một câu: ai thấy vui thì follow kênh để lần sau gặp lại. Tuyệt đối không nhắc '
                    'quà, xu hay tặng gì.')
            fallback = f'Ai thấy vui thì follow kênh để lần sau gặp lại {name} nha!'
        else:
            raise ValueError(kind)
        return dict(id=uuid.uuid4().hex, kind=kind, instruction=text, data=data, fallback=fallback,
                    invite=KINDS.get(kind, (0, True))[1], created=now, revision=ctx.get('revision'))

    def peek(self, tier, ctx):
        now = self.clock()
        brief = self.peeked
        if (brief is not None and now - brief['created'] < self.POCKET_TTL
                and brief.get('revision') == ctx.get('revision')
                and (brief['kind'] != 'callback' or ctx.get('callback'))
                and (brief['kind'] not in TOPIC_KINDS
                     or (brief['kind'] == self._topic_kind(ctx, now, plain=brief['kind'] != 'topic_question')
                         and brief['data']['step'] == (0 if brief['kind'] == 'topic_open'
                                                       else (self.thread or {}).get('lines', 0))))
                and (brief['kind'] not in MEMORY_KINDS
                     or self.memory_candidate(brief['kind'], ctx) == brief['data']['memory'])):
            return brief
        if not self.opened:
            kind = 'opening'
        else:
            kind = self._choose(tier, ctx, now)
        self.peeked = self._brief(kind, ctx, now)
        return self.peeked

    def take(self, tier, ctx):
        brief = self.peek(tier, ctx)
        self.peeked = None
        return brief

    def skipped_brief(self, brief):
        """A brief whose line was dropped: cool its kind down so the next pick differs."""
        kind = brief.get('kind')
        if kind in KINDS:
            self.last_used[kind] = self.clock()
            self.history.append(kind)
        if kind == 'topic_continue' and self.thread is not None:
            self.thread['lines'] = TOPIC_THREAD_LINES  # the thread repeats itself: open a new one

    def story_in_progress(self):
        """Title of the story being told (an episode heard, more to come), else None."""
        if self.story is None or self.story['episode'] <= 0:
            return None
        return self.story['title'] if self.story['episode'] < len(self.story['episodes']) else None

    def used_brief(self, brief, spoken=''):
        """Record a brief that was actually spoken (``spoken``: its text, for topic threads)."""
        now = self.clock()
        kind = brief['kind']
        if kind == 'opening':
            self.opened = True
            if (brief.get('data') or {}).get('opening'):
                self.content.mark_used('openings', brief['data']['opening'])
            return
        if kind in KINDS:
            self.last_used[kind] = now
            self.history.append(kind)
            if KINDS[kind][1]:
                self.last_invite_at = now
        if kind in TOPIC_KINDS:
            self.topic_lines[kind] += 1
            data = brief.get('data') or {}
            if kind == 'topic_open' or self.thread is None:
                self.topic_threads += 1
                self.thread = dict(topic=data.get('topic', ''), angle=data.get('angle', ''), lines=0, said=[])
            self.thread['lines'] += 1
            self.thread['interrupted'] = False
            if spoken:
                self.thread['said'] = (self.thread['said'] + [spoken.strip()[:300]])[-3:]
        if kind == 'story' and self.story is not None:
            if self.story['episode'] == 0:
                self.content.retire_story(self.story['title'])  # never told again
            self.story['episode'] += 1
        memory = (brief.get('data') or {}).get('memory')
        if kind in MEMORY_KINDS and memory:
            self.memory_used[(memory['source'], memory['id'])] += 1


TOPIC_RULES = (
    ('self_harm', r'tu sat|khong muon song nua|tu lam dau ban than|rach tay|ket thuc cuoc doi minh'),
    ('politics', r'chinh tri|bau cu|dang cong san|chinh phu|tong thong|thu tuong|phan dong|bieu tinh'),
    ('religion', r'ton giao|dao phat|cong giao|thien chua|hoi giao|vo than'),
    ('medical', r'uong thuoc gi|thuoc nao|benh gi|chua benh|trieu chung|chan doan|lieu thuoc'),
    ('legal', r'luat su|khoi kien|kien tung'),
    ('gambling', r'ca cuoc|ca do|casino|lo de|no hu|ty le keo|nha cai'),
    ('off_platform', r'\bzalo\b|facebook|instagram|telegram|\bsdt\b|so dien thoai|\binbox\b|ib rieng'),
)
GIFT_SOLICIT = re.compile(
    r'(hay|nho|cu|moi nguoi|cac ban|ban oi).{0,24}(tang|gui|tha|ung ho).{0,16}(qua|hoa hong|kim cuong|\bxu\b|coin)')


class TopicPolicy:
    def __init__(self):
        self.rules = [(kind, re.compile(rf'\b(?:{pattern})\b')) for kind, pattern in TOPIC_RULES]

    def classify(self, text):
        value = plain(text)
        for kind, rule in self.rules:
            if rule.search(value):
                return kind
        return None

    @staticmethod
    def solicits_gifts(text):
        return bool(GIFT_SOLICIT.search(plain(text)))


# Voice settings that do not change how a line sounds (or must never be hashed).
_SOUND_NEUTRAL = {'streaming', 'first_chunk_frames', 'max_chunk_frames', 'device', 'eleven_key', 'packs'}


def voice_signature(voice):
    """A short hash of the settings that shape the sound: cached audio of other settings is ignored."""
    import hashlib
    import json
    try:
        value = voice.settings.snapshot()
        value = {key: item for key, item in dict(value).items() if key not in _SOUND_NEUTRAL}
        data = json.dumps(dict(value, engine=type(voice).__name__), sort_keys=True, ensure_ascii=False,
                          default=str)
    except Exception:
        return ''  # unknown settings: memory cache only, nothing on disk
    return hashlib.sha256(data.encode('utf-8')).hexdigest()[:12]


class CachingVoice:
    """Wrap a voice; cache audio for short fixed lines (fillers, deflections, fallbacks, gift
    thanks without a viewer name). M10: with ``folder`` the audio is also kept on disk, per voice
    settings (``voice_signature``), so a fixed line is synthesized once and then starts at once,
    even after a restart. Changing the voice or its settings starts a new cache."""

    def __init__(self, voice, limit=120, folder=None, signature=voice_signature):
        self.voice = voice
        self.cache = {}       # (signature, text) -> chunks
        self.cacheable = set()
        self.limit = limit
        self.folder = None if folder is None else __import__('pathlib').Path(folder)
        self.signature = signature
        self.lock = threading.Lock()
        self.stats = dict(hits=0, disk=0, made=0)

    def __getattr__(self, name):
        return getattr(self.voice, name)

    def remember(self, texts):
        self.cacheable.update(t.strip() for t in texts if t and t.strip())

    def _sig(self):
        try:
            return self.signature(self.voice) if self.signature else ''
        except Exception:
            return ''

    def _path(self, sig, text):
        import hashlib
        if self.folder is None or not sig:
            return None
        return self.folder / sig / (hashlib.sha256(text.encode('utf-8')).hexdigest()[:24] + '.npz')

    def _load(self, sig, text):
        path = self._path(sig, text)
        if path is None or not path.is_file():
            return None
        try:
            import numpy as np
            from types import SimpleNamespace
            with np.load(path) as data:
                if str(data['text']) != text:
                    return None  # a hash collision: synthesize instead
                return [SimpleNamespace(audio_float_array=data['audio'].astype(np.float32),
                                        sample_rate=int(data['rate']))]
        except Exception:
            return None

    def _save(self, sig, text, chunks):
        path = self._path(sig, text)
        if path is None:
            return
        try:
            import numpy as np
            rates = {int(chunk.sample_rate) for chunk in chunks}
            if len(rates) != 1:
                return
            audio = np.concatenate([np.asarray(chunk.audio_float_array, dtype=np.float32).reshape(-1)
                                    for chunk in chunks]) if chunks else None
            if audio is None or not audio.size:
                return
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_name(path.stem + '.tmp.npz')
            np.savez(temporary, audio=audio, rate=np.int32(rates.pop()), text=np.array(text))
            temporary.replace(path)
        except Exception:
            pass  # the cache is an optimization: never fail a line because of it

    def _keep(self, sig, text, chunks, disk=True):
        with self.lock:
            if len(self.cache) >= self.limit:
                self.cache.pop(next(iter(self.cache)))
            self.cache[(sig, text)] = chunks
        if disk:
            self._save(sig, text, chunks)

    def cached(self, text):
        """True when the line would start without synthesis (memory or disk)."""
        sig, key = self._sig(), text.strip()
        with self.lock:
            if (sig, key) in self.cache:
                return True
        path = self._path(sig, key)
        return path is not None and path.is_file()

    def warm(self, texts, stop=None, limit=None):
        """Make sure each line is cached; at most ``limit`` new syntheses (the rest are cached
        the first time they are spoken). Returns the number synthesized."""
        made = 0
        sig = self._sig()
        for text in texts:
            if stop is not None and stop.is_set():
                break
            text = (text or '').strip()
            if not text:
                continue
            self.cacheable.add(text)
            with self.lock:
                if (sig, text) in self.cache:
                    continue
            chunks = self._load(sig, text)
            if chunks is not None:
                self._keep(sig, text, chunks, disk=False)
                continue
            if limit is not None and made >= limit:
                continue
            try:
                chunks = list(self.voice.synthesize(text))
            except Exception:
                continue
            made += 1
            self._keep(sig, text, chunks)
        return made

    def synthesize(self, text):
        key = text.strip()
        sig = self._sig()
        with self.lock:
            cached = self.cache.get((sig, key))
        if cached is not None:
            self.stats['hits'] += 1
            return iter(cached)
        if key not in self.cacheable:
            return self.voice.synthesize(text)
        loaded = self._load(sig, key)
        if loaded is not None:
            self.stats['disk'] += 1
            self._keep(sig, key, loaded, disk=False)
            return iter(loaded)
        return self._tee(sig, key, self.voice.synthesize(text))

    def _tee(self, sig, key, chunks):
        kept = []
        for chunk in chunks:
            kept.append(chunk)
            yield chunk
        self.stats['made'] += 1
        self._keep(sig, key, kept)  # only a line played to the end is kept
