"""Song gifts: four special gifts pause replies, thank, play the song and loop a VRMA."""
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import numpy as np
import soundfile

import audio_playback
import main
from avatar_actions import ActionSettings
from song_gifts import SongGifts, dance_cue, default_settings, fold
from tiktok_live import LiveComments

PNG = b'\x89PNG\r\n\x1a\n' + bytes(64)


def song_bytes(folder, seconds=2., rate=22050, name='song.mp3'):
    path = Path(folder) / name
    t = np.arange(int(seconds * rate)) / rate
    soundfile.write(str(path), np.stack([np.sin(t * 2200), np.sin(t * 2600)], 1) * .3, rate, format='MP3')
    return path.read_bytes()


def gift_event(name='Rosa', gift_id=8913, user='u1', message='m1'):
    return SimpleNamespace(user=SimpleNamespace(unique_id=user, nickname='An', id=''),
                           gift=SimpleNamespace(id=gift_id, name=name, diamond_count=10, type=0),
                           gift_id=gift_id, repeat_count=1, group_id='', streaking=False,
                           common=SimpleNamespace(msg_id=message), to_user=None)


class SongSettingsTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.root = Path(self.folder.name)
        self.now = 100.
        self.songs = SongGifts(self.root / 'song-gifts', lambda: self.now)

    def tearDown(self):
        self.folder.cleanup()

    def test_defaults_are_four_mid_priced_gifts_with_bundled_pictures(self):
        slots = self.songs.settings['slots']
        self.assertEqual([s['gift_name'] for s in slots], ['Rosa', 'Perfume', 'Doughnut', 'Hand Heart'])
        self.assertEqual([s['coins'] for s in slots], [10, 20, 30, 100])
        for index in range(4):
            path, kind = self.songs.image(index)
            self.assertTrue(path.is_file(), path)
            self.assertEqual(kind, 'image/svg+xml')
        overlay = self.songs.overlay()
        self.assertEqual([s['song'] for s in overlay['slots']], [s['song'] for s in slots])
        self.assertIsNone(overlay['playing'])
        self.songs.configure(dict(self.songs.settings, show_overlay=False))
        self.assertIsNone(self.songs.overlay())

    def test_validation(self):
        good = default_settings()
        for broken, message in [
            (dict(good, slots=good['slots'][:3]), '4'),
            (dict(good, slots=[dict(good['slots'][0], song='  ')] + good['slots'][1:]), 'Tên bài hát'),
            (dict(good, slots=[dict(good['slots'][0], gift_name='perfume')] + good['slots'][1:]), 'ô khác'),
            (dict(good, slots=[dict(good['slots'][0], gift_name='', gift_id=0)] + good['slots'][1:]), 'Gift ID'),
            (dict(good, max_queue=0), 'Số bài'),
            (dict(good, enabled='yes'), 'enabled'),
        ]:
            with self.assertRaisesRegex(ValueError, message):
                self.songs.validate(broken)
        # File names never come from the browser.
        forged = default_settings()
        forged['slots'][0]['audio'] = '../../main.py'
        self.assertEqual(self.songs.validate(forged, self.songs.settings)['slots'][0]['audio'], '')

    def test_files_and_matching(self):
        with self.assertRaisesRegex(ValueError, 'PNG'):
            self.songs.put_file(0, 'image', b'<svg onload=alert(1)>')
        with self.assertRaisesRegex(ValueError, 'nhạc'):
            self.songs.put_file(0, 'audio', b'not a song at all' * 20)
        self.assertIsNone(self.songs.match(8913, 'Rosa'))  # no song file yet
        self.songs.put_file(0, 'image', PNG)
        self.assertEqual(self.songs.image(0)[1], 'image/png')
        snapshot = self.songs.put_file(0, 'audio', song_bytes(self.root), 'Bài ca.mp3')
        slot = snapshot['settings']['slots'][0]
        self.assertTrue(slot['ready'])
        self.assertEqual(slot['audio_name'], 'Bài ca.mp3')
        self.assertAlmostEqual(slot['duration'], 2, delta=.2)
        self.assertEqual(self.songs.match(5, ' rosa ')['index'], 0)  # by the gift name TikTok sends
        self.assertIsNone(self.songs.match(5, 'Rose'))
        value = default_settings()
        value['slots'][0]['gift_id'] = 8913
        self.songs.configure(value)
        self.assertEqual(self.songs.match(8913, 'Other name')['index'], 0)  # an ID wins over the name
        self.assertIsNone(self.songs.match(1, 'Rosa'))
        old = self.songs.settings['slots'][0]['audio']
        self.songs.put_file(0, 'audio', song_bytes(self.root, 1.), 'b.mp3')
        self.assertFalse((self.songs.root / old).exists())  # replaced file removed
        self.songs.clear_file(0, 'image')
        self.assertEqual(self.songs.image(0)[1], 'image/svg+xml')
        self.songs.configure(dict(self.songs.settings, enabled=False))
        self.assertIsNone(self.songs.match(8913, 'Rosa'))
        reloaded = SongGifts(self.songs.root, lambda: self.now)
        self.assertEqual(reloaded.settings, self.songs.settings)

    def test_dance_cue(self):
        actions = ActionSettings(self.root / 'actions')
        wave = actions.put('Vẫy tay', str(Path('avatar_web/models/test.vrma')), 'happy')
        self.assertIsNone(dance_cue(dict(action_id=''), actions, 30))
        dance = actions.put('Happy dance', str(Path('avatar_web/models/test.vrma')), 'happy')
        self.assertEqual(dance_cue(dict(action_id=''), actions, 30)['id'], dance['id'])  # by name
        cue = dance_cue(dict(action_id=wave['id']), actions, 30)
        self.assertEqual((cue['id'], cue['loop']), (wave['id'], 30))
        self.assertEqual(fold('Nhảy Đẹp'), 'nhay dep')


class SongQueueTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.root = Path(self.folder.name)
        self.now = 100.
        self.live = LiveComments(self.root / 'live.json', clock=lambda: self.now, upgraded=True)
        self.live.status = 'connected'
        self.live.songs.put_file(0, 'audio', song_bytes(self.root))

    def tearDown(self):
        self.live.close()
        self.folder.cleanup()

    def gift(self, message, **kwargs):
        return self.live.receive_gift_event(gift_event(message=message, **kwargs), self.live.generation, 'host')

    def test_song_gift_queues_with_its_own_limit_and_waits_longer(self):
        self.live.gifts.configure(dict(self.live.gifts.settings, enabled=False))  # normal gift rules off
        self.gift('a')
        row = self.live.gifts.pending[0]
        self.assertEqual(row['_song']['index'], 0)
        self.assertIn('🎵', row['comment'])
        for message in 'bcd':
            self.gift(message)
        songs = [r for r in self.live.gifts.pending if r.get('_song')]
        self.assertEqual(len(songs), 3)  # max_queue; the 4th is an ordinary (here: ignored) gift
        self.assertEqual(self.live.gifts.rows[-1]['state'], 'ignored')
        self.now += 300  # an ordinary gift expires after 120 s, a song still plays
        taken = self.live.take()
        self.assertEqual(taken['kind'], 'gift')
        self.assertTrue(taken['_song'])
        self.assertTrue(self.live.song_valid(taken))
        self.live.director.revision += 1  # an operator edit does not cut a paid song
        self.assertTrue(self.live.song_valid(taken))
        self.live.operator('pause', {})
        self.assertFalse(self.live.song_valid(taken))

    def test_other_gifts_keep_their_rules(self):
        self.gift('x', name='Rose', gift_id=5655)
        row = self.live.gifts.pending[0]
        self.assertNotIn('_song', row)
        self.assertEqual(row['state'], 'queued')

    def test_song_turn_thanks_plays_and_loops_the_dance(self):
        actions = ActionSettings(self.root / 'actions')
        dance = actions.put('Nhảy', str(Path('avatar_web/models/test.vrma')), 'happy')
        self.gift('a')
        row = self.live.take()
        events, spoken, memory = [], [], Mock()
        cancel = threading.Event()

        def fake_play(path, song_cancel, visual, on_start, **kwargs):
            on_start()
            self.assertTrue(self.live.songs.overlay()['playing'])
            events.append(('play', Path(path).suffix, kwargs['volume']))
            return True

        with patch.object(main, 'notify', lambda kind, value: events.append((kind, value))), \
             patch.object(main, 'ACTION_SETTINGS', actions), \
             patch.object(main, 'speak', lambda voice, text, c, cue=None, **k: spoken.append(text) or True), \
             patch.object(audio_playback, 'play_file', fake_play):
            outcome, text = main.song_gift_turn(None, None, memory, self.live, row, cancel)
        self.assertEqual(outcome, 'replied')
        self.assertEqual(spoken, ['Cảm ơn An đã tặng Hoa hồng Rosa! Mình hát tặng bạn bài Bài hát số 1 nhé!'])
        self.assertEqual(text, spoken[0])
        cue = next(value for kind, value in events if kind == 'avatar_action')
        self.assertEqual(cue['id'], dance['id'])
        self.assertAlmostEqual(cue['loop'], 2, delta=.2)
        kinds = [e[0] for e in events]
        self.assertLess(kinds.index('avatar_action'), kinds.index('play'))
        self.assertLess(kinds.index('play'), len(kinds) - 1 - kinds[::-1].index('speech_finished'))
        self.assertIsNone(self.live.songs.playing)
        memory.add.assert_any_call('assistant', '[Đã hát bài Bài hát số 1 tặng An.]')


class FakeStream:
    def __init__(self, samplerate, channels, dtype, blocksize):
        self.channels, self.written, self.latency = channels, [], .01
        FakeStream.last = self
    def start(self): pass
    def stop(self): pass
    def abort(self): self.aborted = True
    def close(self): pass
    def write(self, data): self.written.append(np.array(data))


class PlayFileTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.path = Path(self.folder.name) / 'song.wav'
        soundfile.write(str(self.path), np.full((22050 * 2, 2), .5, dtype=np.float32), 22050)

    def tearDown(self):
        self.folder.cleanup()

    def test_volume_limit_fade_and_lip_feed(self):
        visual = Mock()
        started = Mock()
        with patch.object(audio_playback.sd, 'OutputStream', FakeStream):
            done = audio_playback.play_file(self.path, threading.Event(), visual, started, volume=.5,
                                            max_seconds=1, fade_seconds=.5)
        self.assertTrue(done)
        started.assert_called_once()
        audio = np.concatenate(FakeStream.last.written)
        self.assertEqual(audio.shape, (22050, 2))  # stereo, cut at 1 s
        self.assertAlmostEqual(float(audio[0, 0]), .25, places=3)  # 0.5 × volume 0.5
        self.assertLess(float(abs(audio[-1, 0])), .01)  # faded out
        self.assertTrue(visual.schedule_output.called)
        visual.clear_output.assert_called_once()

    def test_cancel_stops_at_once(self):
        cancel = threading.Event()
        with patch.object(audio_playback.sd, 'OutputStream', FakeStream):
            done = audio_playback.play_file(self.path, cancel, None, cancel.set)
        self.assertFalse(done)
        self.assertEqual(FakeStream.last.written, [])
        self.assertTrue(FakeStream.last.aborted)


class SongHttpTests(unittest.TestCase):
    def test_settings_upload_image_and_overlay(self):
        from avatar_3d import AvatarServer
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            root = Path(folder)
            live = LiveComments(root / 'live.json')
            actions = ActionSettings(root / 'actions')
            ui = SimpleNamespace(live_comments=live, action_settings=actions, is_ready=True, emit=Mock())
            server = AvatarServer(ui)
            base = f'http://127.0.0.1:{server.http.server_port}'
            def call(path, body=None, kind='application/json', token=server.token):
                headers = {'Origin': base, 'X-Avatar-Token': token, 'Content-Type': kind}
                data = body if isinstance(body, bytes) or body is None else json.dumps(body).encode()
                with urlopen(Request(base + path, headers=headers, data=data), timeout=5) as response:
                    return response.headers.get('Content-Type'), response.read()
            try:
                value = json.loads(call('/api/song-gifts')[1])
                self.assertEqual(len(value['settings']['slots']), 4)
                with self.assertRaises(HTTPError) as error:
                    call('/api/song-gifts', token='wrong')
                self.assertEqual(error.exception.code, 403)
                kind, data = call('/song-gift-image/2')
                self.assertEqual(kind, 'image/svg+xml')
                self.assertIn(b'<svg', data)
                call('/api/song-gifts/file?slot=1&kind=image&name=a.png', PNG, 'application/octet-stream')
                self.assertEqual(call('/song-gift-image/1')[0], 'image/png')
                settings = value['settings']
                settings['slots'][1]['song'] = 'Mưa tháng sáu'
                call('/api/song-gifts', dict(action='save', settings=settings))
                overlay = json.loads(call('/api/live/overlay')[1])
                self.assertEqual(overlay['songs']['slots'][1]['song'], 'Mưa tháng sáu')
                self.assertIn('?v=slot2-image-', overlay['songs']['slots'][1]['image'])
                settings['slots'][1]['action_id'] = 'missing'
                with self.assertRaises(HTTPError) as error:
                    call('/api/song-gifts', dict(action='save', settings=settings))
                self.assertEqual(error.exception.code, 400)
                with self.assertRaises(HTTPError):
                    call('/api/song-gifts', dict(action='test', slot=0))  # no song file
            finally:
                live.close()
                server.close()


class SongMotionTests(unittest.TestCase):
    def test_slot_vrma_is_its_own_file_served_and_preferred(self):
        from avatar_3d import AvatarServer
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            root = Path(folder)
            live = LiveComments(root / 'live.json')
            songs = live.songs
            with self.assertRaisesRegex(ValueError, 'VRMA'):
                songs.put_file(2, 'motion', PNG)
            clip = Path('avatar_web/models/test.vrma').read_bytes()
            songs.put_file(2, 'motion', clip, 'Nhảy.vrma')
            songs.put_file(2, 'audio', song_bytes(root))
            actions = ActionSettings(root / 'actions')
            actions.put('Happy dance', str(Path('avatar_web/models/test.vrma')), 'happy')
            cue = dance_cue(songs.match(1, 'Doughnut'), actions, 12, songs)
            self.assertEqual((cue['id'], cue['name'], cue['loop']), ('song-motion-2', 'Nhảy.vrma', 12))
            self.assertTrue(cue['url'].startswith('/song-gift-motion/2.vrma?v='))
            self.assertEqual(actions.snapshot()[0]['name'], 'Happy dance')  # AI action list untouched
            ui = SimpleNamespace(live_comments=live, action_settings=actions, is_ready=True, emit=Mock())
            server = AvatarServer(ui)
            try:
                base = f'http://127.0.0.1:{server.http.server_port}'
                with urlopen(base + cue['url'], timeout=5) as response:
                    self.assertEqual(response.read(), clip)
                server.dispatch(cue)  # not in the action list, still reaches the avatar
                self.assertEqual(server.events[-1]['url'], cue['url'])
                self.assertEqual(server.events[-1]['loop'], 12)
            finally:
                live.close()
                server.close()
            songs.clear_file(2, 'motion')
            self.assertEqual(dance_cue(songs.match(1, 'Doughnut'), actions, 12, songs)['name'], 'Happy dance')


class GiftMenuTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.root = Path(self.folder.name)
        self.live = LiveComments(self.root / 'live.json', upgraded=True)
        self.live.songs.put_file(0, 'audio', song_bytes(self.root))

    def tearDown(self):
        self.live.close()
        self.folder.cleanup()

    def test_menu_lists_song_gifts_then_seen_then_common(self):
        from song_gifts import gift_menu
        menu = gift_menu(self.live.songs, [dict(gift_id=7, name='Doughnut', diamonds=30), dict(gift_id=8, name='Lion', diamonds=29999)])
        self.assertEqual([g['name'] for g in menu[:4]], ['Rosa', 'Perfume', 'Doughnut', 'Hand Heart'])
        self.assertEqual((menu[0]['song'], menu[0]['ready'], menu[1]['ready']), ('Bài hát số 1', True, False))
        self.assertEqual(menu[4]['name'], 'Lion')  # seen on LIVE; Doughnut not repeated
        self.assertEqual(sum(g['name'] == 'Doughnut' for g in menu), 1)
        self.assertEqual(menu[5]['name'], 'Rose')

    def test_click_joins_the_live_session_without_disconnecting(self):
        live = self.live
        live.source, live.status = 'tiktok', 'connected'
        generation = live.generation
        row_id = live.simulator.inject_gift(dict(gift_id=990001, name='Rosa', viewer='Lan', count=1), on_air=True)
        self.assertEqual((live.source, live.status, live.generation), ('tiktok', 'connected', generation))
        row = next(r for r in live.gifts.rows if r['id'] == row_id)
        self.assertEqual((row['source'], row['verified'], row['state']), ('simulation', False, 'queued'))
        self.assertTrue(row['_song'])
        with self.assertRaisesRegex(ValueError, 'Ngắt TikTok'):  # the gift page keeps its old rule
            live.simulator.inject_gift(dict(gift_id=1, name='Rose', viewer='Lan'))

    def test_http_menu_and_click(self):
        from avatar_3d import AvatarServer
        ui = SimpleNamespace(live_comments=self.live, action_settings=ActionSettings(self.root / 'actions'),
                             is_ready=True, emit=Mock())
        server = AvatarServer(ui)
        base = f'http://127.0.0.1:{server.http.server_port}'
        def call(body=None, token=server.token):
            headers = {'Origin': base, 'X-Avatar-Token': token, 'Content-Type': 'application/json'}
            with urlopen(Request(base + '/api/gift-menu', headers=headers,
                                 data=json.dumps(body).encode() if body else None), timeout=5) as response:
                return json.load(response)
        try:
            menu = call()
            self.assertEqual(menu['target'], 'offline')
            with self.assertRaises(HTTPError):
                call(token='x')
            result = call(dict(gift_id=menu['gifts'][0]['gift_id'], name='Rosa', coins=10, count=1, viewer='Lan'))
            self.assertEqual((result['state'], result['song'], result['target']), ('queued', 'Bài hát số 1', 'simulation'))
            self.assertEqual(self.live.source, 'simulation')
            with self.assertRaises(HTTPError):
                call(dict(gift_id=0, name='Rosa'))
        finally:
            server.close()


if __name__ == '__main__':
    unittest.main()
