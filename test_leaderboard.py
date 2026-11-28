"""M15: Top Viewer leaderboard: points, anti-spam, sources, settings, overlay and reset."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
from urllib.request import Request, urlopen

from leaderboard import Leaderboard
from tiktok_live import LiveComments


class Clock:
    def __init__(self):
        self.now = 1000.

    def __call__(self):
        return self.now


class LeaderboardUnitTests(unittest.TestCase):
    def test_points_ranking_and_comment_throttle(self):
        clock = Clock()
        board = Leaderboard(clock)
        board.add('1', 'An', 50, coins=5)
        clock.now += 1
        board.add('2', 'Bình', 50)
        for _ in range(5):  # five comments in 4 seconds count once
            board.comment('3', 'Chi', 1)
            clock.now += 1
        clock.now += 10
        board.comment('3', 'Chi', 1)
        top = board.top(5)
        self.assertEqual([(r['rank'], r['name'], r['points']) for r in top],
                         [(1, 'An', 50), (2, 'Bình', 50), (3, 'Chi', 2)])  # tie: first to reach wins
        self.assertEqual(top[0]['coins'], 5)
        board.add('1', 'An mới', 1)
        self.assertEqual(board.top(1)[0]['name'], 'An mới')  # latest display name
        self.assertIsNone(board.add('4', 'Dũng', 0))
        self.assertEqual(len(board.top(2)), 2)
        board.reset()
        self.assertEqual(board.top(), [])


class LiveLeaderboardTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.clock = Clock()
        self.live = LiveComments(self.root / 'live.json', clock=self.clock, upgraded=True)
        self.addCleanup(self.live.close)
        self.live._state(self.live.generation, 'connected', 'Replay', 'room')
        self.n = 0

    def comment(self, uid, name, text):
        self.n += 1
        self.clock.now += 11  # past the per-viewer comment gap
        return self.live.receive(uid, name, text, f'c{self.n}', self.live.generation, platform_id=uid)

    def gift(self, uid, name, count, diamonds, source='tiktok', **kwargs):
        self.n += 1
        return self.live.gifts.receive(gift_id=5655, name='Rose', diamonds=diamonds, count=count, user_id=uid,
                                       viewer=name, message_id=f'g{self.n}', source=source,
                                       generation=self.live.generation, **kwargs)

    def board(self):
        return [(r['name'], r['points']) for r in self.live.leaderboard_view()['rows']]

    def test_comments_gifts_and_follows_score(self):
        self.assertIsNone(self.live.leaderboard_view())  # nobody yet: hidden
        self.comment('11', 'An', 'chào chị nha')
        self.comment('11', 'An', 'hôm nay chị chơi game gì')
        self.comment('22', 'Bình', '😀😀😀')  # noise: no points
        self.gift('22', 'Bình', 3, 1)  # 3 coins × 10
        self.live.receive_social('follow', 'Chi', 'f1', self.live.generation, '33')
        self.live.receive_social('follow', 'Chi', 'f2', self.live.generation, '33')  # once per viewer
        self.live.receive_social('share', 'Chi', 's1', self.live.generation, '33')
        self.assertEqual(self.board(), [('Bình', 30), ('Chi', 10), ('An', 2)])

    def test_combo_counts_once_with_its_total(self):
        common = dict(group_id='g', streakable=True)
        self.gift('11', 'An', 1, 1, streaking=True, **common)
        self.gift('11', 'An', 5, 1, streaking=True, **common)
        self.gift('11', 'An', 5, 1, **common)
        self.assertEqual(self.board(), [('An', 50)])

    def test_settings_size_and_switch(self):
        for i in range(8):
            self.gift(str(i), f'Người {i}', 1, i + 1)
        self.assertEqual(len(self.live.leaderboard_view()['rows']), 5)
        self.live.configure({'leaderboard_size': 3, 'points_coin': 1})
        self.assertEqual(self.board(), [('Người 7', 80), ('Người 6', 70), ('Người 5', 60)])
        self.gift('9', 'Mới', 1, 100)
        self.assertEqual(self.board()[0], ('Mới', 100))  # new points use the new rate
        self.live.configure({'leaderboard': False})
        self.assertIsNone(self.live.leaderboard_view())
        for bad in ({'leaderboard_size': 2}, {'points_coin': -1}, {'leaderboard': 'yes'}):
            with self.assertRaises(ValueError):
                self.live.configure(bad)

    def test_simulation_has_its_own_board_and_reset(self):
        self.gift('11', 'An', 1, 5)
        self.gift('sim', 'Thử', 1, 100, source='simulation')
        self.assertEqual(self.board(), [('An', 50)])
        self.live.status = 'disconnected'
        self.live.begin_simulation({})
        self.assertIsNone(self.live.leaderboard_view())
        self.gift('sim', 'Thử', 1, 2, source='simulation')
        view = self.live.leaderboard_view()
        self.assertTrue(view['simulation'])
        self.assertEqual(view['rows'][0]['name'], 'Thử')
        self.live.reset_leaderboard()
        self.assertIsNone(self.live.leaderboard_view())

    def test_reconnect_same_account_keeps_board_new_live_starts_over(self):
        live = self.live
        live.status = 'disconnected'
        live.configure({'username': 'kenh_test'})
        live._last_account = 'kenh_test'
        live.boards['tiktok'].add('11', 'An', 40)
        live._worker = Mock()  # no network

        def connect():
            live.connect()
            live.thread.join(2)
            live.disconnect()
        connect()
        self.assertEqual(live.boards['tiktok'].top()[0]['points'], 40)
        self.clock.now += 7300  # more than 2 h later: another LIVE
        connect()
        self.assertEqual(live.boards['tiktok'].top(), [])


class LeaderboardHttpTests(unittest.TestCase):
    def test_overlay_and_reset_action(self):
        from avatar_3d import AvatarServer
        from avatar_actions import ActionSettings
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            root = Path(folder)
            live = LiveComments(root / 'live.json', upgraded=True)
            live.status = 'connected'
            live.boards['tiktok'].add('1', 'An', 120)
            ui = SimpleNamespace(live_comments=live, action_settings=ActionSettings(root / 'a'), is_ready=True, emit=Mock())
            server = AvatarServer(ui)
            base = f'http://127.0.0.1:{server.http.server_port}'
            try:
                with urlopen(base + '/api/live/overlay', timeout=5) as response:
                    board = json.load(response)['leaderboard']
                self.assertEqual(board['rows'], [dict(rank=1, name='An', points=120, coins=0)])
                request = Request(base + '/api/live', data=json.dumps(dict(action='leaderboard_reset')).encode(),
                                  headers={'Origin': base, 'X-Avatar-Token': server.token, 'Content-Type': 'application/json'})
                with urlopen(request, timeout=5) as response:
                    self.assertEqual(json.load(response)['leaderboard'], [])
            finally:
                live.status = 'disconnected'
                live.close()
                server.close()


if __name__ == '__main__':
    unittest.main()
