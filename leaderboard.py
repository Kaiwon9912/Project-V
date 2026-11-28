"""Top Viewer leaderboard: points per viewer for one LIVE, shown on the stage.

Points (configurable in the control room): every coin of a gift, a comment (at most one
counted per viewer every COMMENT_GAP seconds, so spamming does not climb the board), a follow
and a share (once per viewer). Real TikTok and simulation keep separate boards; the real
board starts over with each Connect.
"""
import threading

COMMENT_GAP = 10.0
NAME_LIMIT = 40


class Leaderboard:
    def __init__(self, clock, lock=None):
        self.clock = clock
        self.lock = lock or threading.RLock()
        self.reset()

    def reset(self):
        with self.lock:
            self.rows = {}  # key -> dict(name, points, gifts, comments, at)
            self.comment_at = {}

    def _row(self, key, name):
        key = str(key or name)[:100]
        row = self.rows.get(key)
        if row is None:
            row = self.rows[key] = dict(name='', points=0, coins=0, comments=0, at=self.clock())
        name = ' '.join(str(name or '').split())[:NAME_LIMIT]
        if name:
            row['name'] = name  # keep the latest display name
        return row

    def add(self, key, name, points, coins=0):
        """Add points to a viewer; returns the new total (0 points are ignored)."""
        if points <= 0 or not (key or name):
            return None
        with self.lock:
            row = self._row(key, name)
            row['points'] += points
            row['coins'] += coins
            row['at'] = self.clock()
            return row['points']

    def comment(self, key, name, points):
        """A comment counts at most once per viewer every COMMENT_GAP seconds."""
        if points <= 0:
            return None
        with self.lock:
            now = self.clock()
            key = str(key or name)[:100]
            if now - self.comment_at.get(key, float('-inf')) < COMMENT_GAP:
                return None
            self.comment_at[key] = now
            total = self.add(key, name, points)
            self.rows[key]['comments'] += 1
            return total

    def top(self, size=5):
        """Best first; ties go to whoever reached the score first."""
        with self.lock:
            ranked = sorted(self.rows.values(), key=lambda r: (-r['points'], r['at']))[:size]
            return [dict(rank=i + 1, name=r['name'] or 'Người xem', points=r['points'], coins=r['coins'])
                    for i, r in enumerate(ranked)]

    def __len__(self):
        return len(self.rows)
