"""Deterministic 2048 and timed audience voting for TikTok LIVE."""
import json
from pathlib import Path
import random
import secrets
import threading
import time
import unicodedata
import uuid


DIRECTIONS = ('UP', 'DOWN', 'LEFT', 'RIGHT')
LABELS = dict(UP='lên', DOWN='xuống', LEFT='trái', RIGHT='phải')
VOTE_COMMANDS = {
    'u': 'UP', 'up': 'UP', 'lên': 'UP', 'len': 'UP',
    'd': 'DOWN', 'down': 'DOWN', 'xuống': 'DOWN', 'xuong': 'DOWN',
    'l': 'LEFT', 'left': 'LEFT', 'trái': 'LEFT', 'trai': 'LEFT',
    'r': 'RIGHT', 'right': 'RIGHT', 'phải': 'RIGHT', 'phai': 'RIGHT',
}
EMPTY_BOARD = ((0, 0, 0, 0),) * 4


def _merge(line):
    tiles = [value for value in line if value]
    merged, gain = [], 0
    index = 0
    while index < len(tiles):
        value = tiles[index]
        index += 1
        if index < len(tiles) and value == tiles[index]:
            value *= 2
            gain += value
            index += 1
        merged.append(value)
    return tuple(merged + [0] * (4 - len(merged))), gain


def slide(board, direction):
    """Calculate a 2048 slide without mutating the board or adding a tile."""
    if direction not in DIRECTIONS:
        raise ValueError('INVALID_ACTION: chọn UP, DOWN, LEFT hoặc RIGHT.')
    vertical = direction in ('UP', 'DOWN')
    reverse = direction in ('RIGHT', 'DOWN')
    lines = zip(*board) if vertical else board
    moved, score = [], 0
    for line in lines:
        result, gain = _merge(line[::-1] if reverse else line)
        moved.append(result[::-1] if reverse else result)
        score += gain
    return tuple(zip(*moved)) if vertical else tuple(moved), score


class Game2048:
    """Authoritative board and pseudorandom tile stream for a single game."""

    def __init__(self, seed):
        self.board = EMPTY_BOARD
        self.score = 0
        self.rng = random.Random(seed)
        self._spawn()
        self._spawn()

    def _spawn(self):
        spaces = [(row, col) for row in range(4) for col in range(4) if not self.board[row][col]]
        row, col = self.rng.choice(spaces)
        tile = 4 if self.rng.random() < .1 else 2
        board = list(self.board)
        board[row] = board[row][:col] + (tile,) + board[row][col + 1:]
        self.board = tuple(board)

    def legal_actions(self):
        return [direction for direction in DIRECTIONS if slide(self.board, direction)[0] != self.board]

    def preferred_action(self, legal):
        def score(direction):
            moved, gain = slide(self.board, direction)
            spaces = sum(row.count(0) for row in moved)
            largest = max(map(max, moved))
            corner = max(moved[0][0], moved[0][-1], moved[-1][0], moved[-1][-1])
            return spaces, corner == largest, gain
        return max(legal, key=score)

    def step(self, direction):
        moved, gain = slide(self.board, direction)
        if moved == self.board:
            raise ValueError('INVALID_ACTION: nước đi này không thay đổi bàn cờ.')
        self.board = moved
        self.score += gain
        self._spawn()
        return gain


class LiveGame:
    """Thread-safe game director. Drive tick() on a clock independent of speech."""

    def __init__(self, clock=time.monotonic, record_path=None, *, auto_interval=4, vote_interval=45, vote_duration=12):
        self.clock = clock
        self.record_path = Path(record_path) if record_path is not None else None
        self.auto_interval, self.vote_interval, self.vote_duration = auto_interval, vote_interval, vote_duration
        self.lock = threading.RLock()
        self.game = None
        self.game_id = self.seed = None
        self.version = 0
        self.status = 'idle'
        self.next_auto = self.next_vote = 0
        self.vote_until = None
        self.ballots = {}
        self.moves = []
        self.last_move = None
        self.commentary = None
        self.record_error = False

    def start(self, seed=None):
        if seed is None:
            seed = secrets.randbelow(2**32)
        if type(seed) is not int or not 0 <= seed < 2**32:
            raise ValueError('Seed 2048 phải là số nguyên từ 0 đến 4294967295.')
        with self.lock:
            self.game = Game2048(seed)
            self.game_id = '2048-' + uuid.uuid4().hex
            self.seed = seed
            self.version += 1
            self.status = 'running'
            self.moves = []
            self.last_move = self.commentary = None
            self._reset_timers()
            self._record()
            return self.snapshot()

    def _reset_timers(self):
        now = self.clock()
        self.next_auto = now + self.auto_interval
        self.next_vote = now + self.vote_interval
        self._close_vote()

    def _close_vote(self):
        self.vote_until = None
        self.ballots.clear()

    def _tally(self):
        tally = dict.fromkeys(DIRECTIONS, 0)
        for direction in self.ballots.values():
            tally[direction] += 1
        return tally

    def snapshot(self):
        with self.lock:
            board = self.game.board if self.game else EMPTY_BOARD
            legal = self.game.legal_actions() if self.game else []
            maximum = max(map(max, board))
            vote = None
            if self.vote_until is not None:
                vote = dict(remaining_s=max(0, self.vote_until - self.clock()), tally=self._tally())
            return dict(game_id=self.game_id, seed=self.seed, version=self.version, status=self.status,
                        board=[list(row) for row in board], score=self.game.score if self.game else 0,
                        max_tile=maximum, won=maximum >= 2048, game_over=bool(self.game and not legal),
                        legal_actions=legal, vote=vote, last_move=dict(self.last_move) if self.last_move else None,
                        record_error=self.record_error)

    def _record(self):
        if self.record_path is None:
            return
        temporary = self.record_path.with_suffix('.tmp')
        try:
            self.record_path.parent.mkdir(parents=True, exist_ok=True)
            record = self.snapshot()
            record.pop('record_error')
            record['moves'] = self.moves
            temporary.write_text(json.dumps(record, ensure_ascii=False), encoding='utf-8')
            temporary.replace(self.record_path)
            self.record_error = False
        except OSError:
            self.record_error = True

    def _announce(self, text, *, terminal=False):
        self.commentary = dict(text=text, game_id=self.game_id, version=self.version, terminal=terminal)

    def open_vote(self):
        with self.lock:
            if self.status != 'running':
                raise ValueError('Bắt đầu hoặc tiếp tục ván 2048 trước khi mở bình chọn.')
            if self.vote_until is None:
                self.vote_until = self.clock() + self.vote_duration
                legal = self.game.legal_actions()
                choices = ', '.join(f'{direction[0]} để đi {LABELS[direction]}' for direction in legal)
                self._announce('Mời mọi người chọn nước tiếp theo. Gõ ' + choices + '.')
            return self.snapshot()

    def offer_vote(self, actor_id, text):
        if not isinstance(text, str) or len(text) > 20:
            return False
        command = unicodedata.normalize('NFC', text.strip()).casefold()
        direction = VOTE_COMMANDS.get(command)
        with self.lock:
            if direction is None or self.vote_until is None:
                return False
            if isinstance(actor_id, str) and actor_id and self.clock() < self.vote_until and (
                actor_id in self.ballots or len(self.ballots) < 10000
            ):
                self.ballots[actor_id] = direction
            return True

    def _apply(self, direction, origin):
        before = max(map(max, self.game.board))
        gain = self.game.step(direction)
        self.version += 1
        self.last_move = dict(move=direction, origin=origin, score_gain=gain)
        self.moves.append(dict(self.last_move))
        self.next_auto = self.clock() + self.auto_interval
        maximum = max(map(max, self.game.board))
        self.commentary = None
        if not self.game.legal_actions():
            self.status = 'finished'
            self._announce(f'Hết nước đi rồi. Ván này đạt {self.game.score} điểm và ô lớn nhất là {maximum}.',
                           terminal=True)
        elif before < 2048 <= maximum:
            self._announce(f'Mình ghép được ô {maximum} rồi! Điểm hiện tại là {self.game.score}.')
        elif origin == 'vote':
            self._announce(f'Kết quả bình chọn là đi {LABELS[direction]}. Điểm hiện tại là {self.game.score}.')
        elif origin == 'vote_fallback':
            self._announce(f'Chưa có phiếu hợp lệ. Mình đi {LABELS[direction]}, điểm hiện tại là {self.game.score}.')
        elif maximum > before and maximum >= 64:
            self._announce(f'Mình vừa ghép được ô {maximum}.')
        self._record()

    def step(self, move, expected_version):
        with self.lock:
            if type(expected_version) is not int or self.version != expected_version:
                raise ValueError('VERSION_CONFLICT: bàn cờ đã đổi. Hãy tải trạng thái mới.')
            if self.status != 'running':
                raise ValueError('Ván 2048 chưa chạy.')
            if move not in self.game.legal_actions():
                raise ValueError('INVALID_ACTION: nước đi không hợp lệ.')
            if self.vote_until is not None:
                self._close_vote()
                self.next_vote = self.clock() + self.vote_interval
            self._apply(move, 'operator')
            return self.snapshot()

    def tick(self):
        with self.lock:
            if self.status != 'running':
                return
            now = self.clock()
            if self.vote_until is not None:
                if now < self.vote_until:
                    return
                tally = self._tally()
                legal = self.game.legal_actions()
                highest = max(tally[direction] for direction in legal)
                choices = [direction for direction in legal if tally[direction] == highest]
                self._close_vote()
                self.next_vote = now + self.vote_interval
                self._apply(self.game.preferred_action(choices), 'vote' if highest else 'vote_fallback')
            elif now >= self.next_vote:
                self.open_vote()
            elif now >= self.next_auto:
                self._apply(self.game.preferred_action(self.game.legal_actions()), 'auto')

    def pause(self):
        with self.lock:
            if self.status == 'running':
                self.status = 'paused'
                self.version += 1
            self.commentary = None
            self._close_vote()
            return self.snapshot()

    def resume(self):
        with self.lock:
            if self.status == 'paused':
                self.status = 'running'
                self._reset_timers()
            return self.snapshot()

    def stop(self):
        with self.lock:
            if self.game:
                self.status = 'stopped'
                self.version += 1
                self.commentary = None
                self._close_vote()
                self._record()
            return self.snapshot()

    def take_commentary(self):
        with self.lock:
            row = self.commentary
            self.commentary = None
            return row

    def valid_commentary(self, row):
        with self.lock:
            return (row['game_id'] == self.game_id and row['version'] == self.version
                    and (self.status == 'running' or self.status == 'finished' and row['terminal']))
