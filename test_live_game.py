import json
from pathlib import Path
import tempfile
import unittest

from live_game import Game2048, LiveGame, slide


class LiveGameTests(unittest.TestCase):
    def setUp(self):
        self.now = 100.0
        self.game = LiveGame(clock=lambda: self.now)

    def test_merge_once_per_tile_in_each_direction(self):
        board = ((2, 2, 2, 2), (2, 4, 0, 2), (4, 0, 2, 0), (4, 2, 2, 0))
        left, gain = slide(board, 'LEFT')
        self.assertEqual(left, ((4, 4, 0, 0), (2, 4, 2, 0), (4, 2, 0, 0), (4, 4, 0, 0)))
        self.assertEqual(gain, 12)
        self.assertEqual(slide(board, 'RIGHT')[0][0], (0, 0, 4, 4))
        self.assertEqual([row[0] for row in slide(board, 'UP')[0]], [4, 8, 0, 0])
        self.assertEqual([row[0] for row in slide(board, 'DOWN')[0]], [0, 0, 4, 8])

    def test_seed_and_record_replay_match_state(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            path = Path(folder) / 'game.json'
            game = LiveGame(clock=lambda: self.now, record_path=path)
            state = game.start(42)
            for _ in range(10):
                self.now += 4
                game.tick()
            record = json.loads(path.read_text(encoding='utf-8'))
            self.assertEqual(record['game_id'], state['game_id'])
            self.assertEqual(len(record['moves']), 10)
            replay = Game2048(record['seed'])
            for move in record['moves']:
                self.assertEqual(replay.step(move['move']), move['score_gain'])
            self.assertEqual([list(row) for row in replay.board], record['board'])
            self.assertEqual(replay.score, record['score'])

    def test_vote_deadline_accepts_one_ballot_per_actor_and_filters_illegal(self):
        state = self.game.start(5)
        self.game.game.board = ((2, 0, 0, 0),) + ((0, 0, 0, 0),) * 3
        self.game.open_vote()
        self.assertFalse(self.game.offer_vote('a', 'up; exit'))
        self.assertTrue(self.game.offer_vote(None, 'd'))
        self.assertTrue(self.game.offer_vote('a', 'D'))
        self.assertTrue(self.game.offer_vote('a', 'pha\u0309i'))
        self.assertTrue(self.game.offer_vote('b', 'lên'))
        self.assertTrue(self.game.offer_vote('c', 'up'))
        vote = self.game.snapshot()['vote']
        self.assertEqual(vote['tally'], dict(UP=2, DOWN=0, LEFT=0, RIGHT=1))
        self.now += 11
        self.game.tick()
        self.assertEqual(self.game.snapshot()['version'], state['version'])
        self.now += 1
        self.assertTrue(self.game.offer_vote('late', 'd'))
        self.game.tick()
        final = self.game.snapshot()
        self.assertEqual(final['last_move']['move'], 'RIGHT')
        self.assertEqual(final['last_move']['origin'], 'vote')
        self.assertIsNone(final['vote'])
        commentary = self.game.take_commentary()
        self.assertTrue(self.game.valid_commentary(commentary))
        self.assertIn('phải', commentary['text'])

    def test_pause_cancels_vote_and_stop_blocks_future_moves(self):
        self.game.start(5)
        self.game.open_vote()
        opening = self.game.take_commentary()
        paused = self.game.pause()
        self.assertIsNone(paused['vote'])
        self.assertFalse(self.game.valid_commentary(opening))
        self.now += 60
        self.game.tick()
        self.assertEqual(self.game.snapshot()['version'], paused['version'])
        self.game.resume()
        self.now += 4
        self.game.tick()
        self.assertEqual(self.game.snapshot()['version'], paused['version'] + 1)
        stopped = self.game.stop()
        self.now += 60
        self.game.tick()
        self.assertEqual(self.game.snapshot(), stopped)

    def test_stale_and_invalid_operator_actions_preserve_board_and_rng(self):
        state = self.game.start(1)
        version = state['version']
        with self.assertRaisesRegex(ValueError, 'INVALID_ACTION'):
            self.game.step('EXIT', version)
        with self.assertRaisesRegex(ValueError, 'VERSION_CONFLICT'):
            self.game.step('LEFT', version - 1)
        self.assertEqual(self.game.snapshot(), state)
        legal = state['legal_actions'][0]
        updated = self.game.step(legal, version)
        reference = Game2048(1)
        reference.step(legal)
        self.assertEqual([list(row) for row in reference.board], updated['board'])
        self.game.start(2)
        with self.assertRaisesRegex(ValueError, 'VERSION_CONFLICT'):
            self.game.step(legal, updated['version'])

    def test_terminal_commentary_uses_real_score(self):
        state = self.game.start(4)
        self.game.game.board = ((2, 4, 2, 2), (4, 2, 4, 4), (2, 4, 2, 2), (4, 2, 4, 0))
        # There is one empty cell. Sliding down fills it, spawning the final tile above.
        final = self.game.step('DOWN', state['version'])
        self.assertTrue(final['game_over'])
        self.assertEqual(final['status'], 'finished')
        event = self.game.take_commentary()
        self.assertTrue(self.game.valid_commentary(event))
        self.assertIn(f"{final['score']} điểm", event['text'])


if __name__ == '__main__':
    unittest.main()
