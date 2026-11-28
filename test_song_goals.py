"""Song gift goals: gifts add up (e.g. 0/500 Rose) and the song plays when the goal is reached."""
from pathlib import Path
import tempfile
import unittest

from song_gifts import SongGifts, backers_text
from test_song_gifts import song_bytes
from tiktok_live import LiveComments


class SongGoalTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.now = 100.
        self.live = LiveComments(self.root / 'live.json', clock=lambda: self.now, upgraded=True)
        self.addCleanup(self.live.close)
        self.live.status = 'connected'
        self.songs = self.live.songs
        self.songs.put_file(0, 'audio', song_bytes(self.root))
        self.set_goal(500)
        self.sent = 0

    def set_goal(self, goal, **changes):
        value = self.songs.snapshot()['settings']
        value['slots'][0].update(goal=goal, **changes)
        self.songs.configure(value)

    def gift(self, viewer, count, source='tiktok', name='Rosa'):
        self.sent += 1
        row_id = self.live.gifts.receive(gift_id=8913, name=name, diamonds=10, count=count, user_id='id-' + viewer,
                                         viewer=viewer, message_id=f'm{self.sent}', source=source,
                                         generation=self.live.generation)
        return next(r for r in self.live.gifts.rows if r['id'] == row_id)

    def songs_waiting(self):
        return [r for r in self.live.gifts.pending if r.get('_song')]

    def overlay_slot(self, source='tiktok'):
        return self.songs.overlay(0, source)['slots'][0]

    def test_gifts_add_up_until_the_goal_then_the_song_plays(self):
        self.assertEqual((self.overlay_slot()['count'], self.overlay_slot()['goal']), (0, 500))
        first = self.gift('An', 200)
        self.assertNotIn('_song', first)  # not yet: thanked like an ordinary gift
        self.assertEqual(first['state'], 'queued')
        self.assertIn('200/500', first['comment'])
        self.gift('Bình', 250)
        self.assertEqual(self.overlay_slot()['count'], 450)
        self.assertFalse(self.songs_waiting())
        last = self.gift('Chi', 100)
        self.assertTrue(last['_song'])
        self.assertEqual(last['_backers'], ['Bình', 'An', 'Chi'])  # most gifts first
        self.assertEqual(self.overlay_slot()['count'], 50)  # the extra 50 count toward the next song
        intro = self.songs.intro_text(last)
        self.assertIn('Bình, An và Chi', intro)
        self.songs.settings['intro'] = 'Đủ {count}/{goal} {gift}!'
        self.assertEqual(self.songs.intro_text(last), 'Đủ 500/500 Hoa hồng Rosa!')

    def test_one_big_gift_can_fill_the_goal_twice_within_the_queue_limit(self):
        self.gift('An', 1000)
        self.assertEqual(len(self.songs_waiting()), 2)
        self.gift('Bình', 2000)  # 4 more songs earned, 1 place left in the queue (max 3)
        self.assertEqual(len(self.songs_waiting()), 3)
        self.assertEqual(self.overlay_slot()['count'], 500)  # shown capped at the goal
        self.assertEqual(self.songs.progress['tiktok'][0], 1500)  # kept, not lost
        self.live.gifts.pending.clear()
        self.gift('Chi', 1)  # room again: the next gift releases what was earned
        self.assertEqual(len(self.songs_waiting()), 3)

    def test_goal_one_keeps_one_song_per_gift(self):
        self.set_goal(1)
        self.gift('An', 5)
        self.assertEqual(len(self.songs_waiting()), 1)
        self.assertIsNone(self.overlay_slot().get('count') or None)

    def test_test_gifts_never_fill_the_real_goal(self):
        self.gift('An', 300)
        self.gift('Thử', 499, source='simulation')
        self.assertEqual((self.overlay_slot()['count'], self.overlay_slot('simulation')['count']), (300, 499))
        self.assertTrue(self.gift('Thử', 1, source='simulation')['_song'])
        self.assertEqual(self.overlay_slot()['count'], 300)
        self.live.status = 'disconnected'
        self.live.begin_simulation({})  # every simulation starts at 0
        self.assertEqual(self.songs.progress['simulation'][0], 0)

    def test_progress_survives_restart_and_resets(self):
        self.gift('An', 120)
        again = SongGifts(self.songs.root, lambda: self.now)
        self.assertEqual(again.progress['tiktok'][0], 120)
        self.assertEqual(again.backers['tiktok'][0], {'An': 120})
        self.set_goal(800)  # a new goal keeps the count
        self.assertEqual(self.songs.progress['tiktok'][0], 120)
        self.set_goal(800, gift_name='Rose')  # another gift starts over
        self.assertEqual(self.songs.progress['tiktok'][0], 0)
        self.gift('An', 70, name='Rose')
        self.songs.reset_progress(0)
        self.assertEqual(SongGifts(self.songs.root, lambda: self.now).progress['tiktok'][0], 0)
        with self.assertRaisesRegex(ValueError, 'Số quà cần nhận'):
            self.set_goal(-5)
        with self.assertRaisesRegex(ValueError, 'Số quà cần nhận'):
            self.set_goal(100001)

    def test_backers_text(self):
        self.assertEqual(backers_text(['A']), 'A')
        self.assertEqual(backers_text(['A', 'B']), 'A và B')
        self.assertEqual(backers_text(['A', 'B', 'C', 'D', 'E']), 'A, B, C và 2 bạn khác')
        self.assertEqual(backers_text([]), '')


if __name__ == '__main__':
    unittest.main()
