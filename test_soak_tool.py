"""tools/soak_test.py: traffic, readings, trends, verdict and a short run against a test server."""
import json
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent / 'tools'))
import soak_test  # noqa: E402
from avatar_3d import AvatarServer  # noqa: E402
from tiktok_live import LiveComments  # noqa: E402


class ReadingTests(unittest.TestCase):
    def test_url_pid_and_gpu(self):
        self.assertEqual(soak_test.parse_url('http://127.0.0.1:58350/control.html#abc'),
                         ('http://127.0.0.1:58350', 58350, 'abc'))
        for bad in ('http://127.0.0.1:58350/control.html', 'https://example.com:1/#x', 'http://10.0.0.2:5/#x'):
            with self.assertRaises(ValueError):
                soak_test.parse_url(bad)
        netstat = ('  TCP    0.0.0.0:135            0.0.0.0:0              LISTENING       1200\n'
                   '  TCP    127.0.0.1:58350        0.0.0.0:0              LISTENING       35352\n'
                   '  TCP    127.0.0.1:58350        127.0.0.1:60001        ESTABLISHED     35352\n')
        self.assertEqual(soak_test.listening_pid(58350, netstat), 35352)
        self.assertIsNone(soak_test.listening_pid(9999, netstat))
        self.assertEqual(soak_test.gpu_stats('12839, 51, 12, 45.20\n'),
                         dict(gpu_mem_mb=12839., gpu_temp_c=51., gpu_util=12., gpu_power_w=45.2))
        self.assertEqual(soak_test.gpu_stats('12839, 51, 12, [N/A]')['gpu_power_w'], None)
        self.assertEqual(soak_test.gpu_stats(''), {})

    def test_log_tail_reads_only_new_complete_simulated_lines(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            path = Path(folder) / 'responses.jsonl'
            path.write_text(json.dumps(dict(kind='simulation', status='completed')) + '\n', encoding='utf-8')
            tail = soak_test.LogTail(path)  # starts at the end: older turns are not this run's
            self.assertEqual(tail.read(), [])
            with path.open('a', encoding='utf-8') as out:
                out.write(json.dumps(dict(kind='simulation', status='error')) + '\n')
                out.write(json.dumps(dict(kind='user', status='completed')) + '\n')
                out.write('{"kind": "simulation", "sta')  # still being written
            self.assertEqual([r['status'] for r in tail.read()], ['error'])
            with path.open('a', encoding='utf-8') as out:
                out.write('tus": "interrupted"}\n')
            self.assertEqual([r['status'] for r in tail.read()], ['interrupted'])
            path.write_text('', encoding='utf-8')  # cleared from the Memory tab
            self.assertEqual(tail.read(), [])
            path.write_text(json.dumps(dict(kind='simulation', status='completed')) + '\n', encoding='utf-8')
            self.assertEqual(len(tail.read()), 1)

    def test_turn_stats(self):
        rows = [dict(event_type='comment', status='completed', first_audio_ms=2000, total_ms=9000),
                dict(event_type='comment', status='interrupted', first_audio_ms=4000, total_ms=12000, filler='Ờm…'),
                dict(event_type='idle', status='completed', first_audio_ms=20000),
                dict(event_type='gift', status='error')]
        stats = soak_test.turn_stats(rows)
        self.assertEqual((stats['turns'], stats['completed'], stats['interrupted'], stats['errors']), (4, 2, 1, 1))
        self.assertEqual((stats['idle_turns'], stats['fillers'], stats['first_audio_max_s']), (1, 1, 4.0))


class TrafficTests(unittest.TestCase):
    def test_cycle_has_busy_and_quiet_stretches_and_gifts(self):
        traffic = soak_test.Traffic(cycle_s=600, seed=3, gifts_every_s=60, pool=['a', 'b'])
        per_phase, gifts = {}, 0
        for second in range(1200):
            for action in traffic.due(second):
                if action[0] == 'gift':
                    gifts += 1
                    self.assertIn('gift_id', action[1])
                else:
                    phase = traffic.phase(second)[0]
                    per_phase[phase] = per_phase.get(phase, 0) + 1
        self.assertNotIn('vắng', per_phase)
        self.assertGreater(per_phase['đông'] / (.17 * 1200), per_phase['vừa'] / (.58 * 1200))
        self.assertGreater(gifts, 5)


class VerdictTests(unittest.TestCase):
    def samples(self, ram_per_hour):
        return [dict(elapsed_min=m, app_private_mb=1000 + ram_per_hour * m / 60, gpu_temp_c=60) for m in range(0, 240, 5)]

    def test_slope_and_levels(self):
        self.assertAlmostEqual(soak_test.slope_per_hour(self.samples(40), 'app_private_mb'), 40, places=3)
        self.assertIsNone(soak_test.slope_per_hour(self.samples(40)[:3], 'app_private_mb'))
        turns = [dict(status='completed', event_type='comment', first_audio_ms=3000, _at=i) for i in range(100)]
        levels = dict((text.split(':')[0], level) for level, text in soak_test.verdict(self.samples(5), turns, [], 0))
        self.assertEqual(levels['RAM riêng của app'], 0)
        self.assertEqual(max(levels.values()), 0)
        bad = soak_test.verdict(self.samples(150), turns[:50] + [dict(t, status='error') for t in turns[50:]], [400], 3)
        self.assertEqual(max(level for level, _ in bad), 2)
        self.assertIn((2, 'Không có lượt nói nào được ghi: app không trả lời bình luận giả lập.'),
                      soak_test.verdict(self.samples(0), [], [], 0))


class ShortRunTests(unittest.TestCase):
    def test_short_run_against_a_test_server(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            folder = Path(folder)
            live = LiveComments(folder / 'live.json', upgraded=True)
            server = AvatarServer(SimpleNamespace(live_comments=live, is_ready=True, emit=Mock()))
            server.model, server.view_path = folder / 'absent.vrm', folder / 'view.json'
            log = folder / 'responses.jsonl'
            log.write_text('', encoding='utf-8')
            now = [1_000_000.0]

            def sleep(seconds):
                now[0] += seconds
                if int(now[0]) % 20 == 0:  # the app answers now and then
                    with log.open('a', encoding='utf-8') as out:
                        out.write(json.dumps(dict(kind='simulation', event_type='comment', status='completed',
                                                  first_audio_ms=3100, total_ms=9000)) + '\n')
            try:
                with patch.object(soak_test, 'process_stats', return_value=dict(app_private_mb=900.)), \
                        patch.object(soak_test, 'gpu_stats', return_value=dict(gpu_mem_mb=8000., gpu_temp_c=55.)), \
                        patch.object(soak_test, 'ollama_vram', return_value=dict(models_vram_mb=6000.)), \
                        patch('builtins.print'):
                    url = f'http://127.0.0.1:{server.http.server_port}/control.html#{server.token}'
                    title = soak_test.main(['--url', url, '--hours', '0.05', '--every', '30', '--cycle-min', '2',
                                            '--gift-every-min', '0.5', '--out', str(folder / 'soak'), '--log', str(log)],
                                           clock=lambda: now[0], sleep=sleep)
                self.assertIn(title, ('ĐẠT', 'CẦN XEM'))
                rows = (folder / 'soak').glob('*.csv')
                text = next(rows).read_text(encoding='utf-8-sig').splitlines()
                self.assertGreaterEqual(len(text), 6)
                report = next((folder / 'soak').glob('*.md')).read_text(encoding='utf-8')
                self.assertIn('Chạy thử dài', report)
                self.assertGreater(int(text[-1].split(',')[3]), 5)  # comments were injected into the app
                self.assertEqual(live.source, 'simulation')
                self.assertEqual(live.status, 'disconnected')  # stopped at the end
            finally:
                server.close()
                live.close()


if __name__ == '__main__':
    unittest.main()
