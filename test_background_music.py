"""Background music: loop, volume, and a pause around song gifts (the four VIP slots)."""
import json
from pathlib import Path
import tempfile
import threading
import time
import unittest
from types import SimpleNamespace
from unittest.mock import patch

import numpy as np

import main
from background_music import BackgroundMusic, validate

RATE = 1000


class Source:
    """A fake decoded file: ``frames`` samples of value 1.0, mono."""

    def __init__(self, frames):
        self.samplerate, self.channels, self.frames = RATE, 1, frames
        self.at = 0
        self.closed = False

    def read(self, count, dtype='float32', always_2d=True):
        part = min(count, self.frames - self.at)
        self.at += part
        return np.ones((part, 1), dtype=np.float32)

    def seek(self, frame):
        self.at = frame

    def close(self):
        self.closed = True


class Stream:
    def __init__(self):
        self.blocks, self.running, self.lock = [], False, threading.Lock()

    def start(self):
        self.running = True

    def stop(self):
        self.running = False

    abort = stop

    def close(self):
        self.running = False

    def write(self, block):
        with self.lock:
            self.blocks.append(block.copy())
        time.sleep(len(block) / RATE / 20)  # 20× faster than real time

    def samples(self):
        with self.lock:
            return np.concatenate(self.blocks).reshape(-1) if self.blocks else np.zeros(0)


def wait(condition, timeout=3.):
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if condition():
            return True
        time.sleep(.01)
    return False


class BackgroundMusicTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.sources, self.stream = [], Stream()

        def open_source(path):
            source = Source(self.frames)
            self.sources.append(source)
            return source
        self.frames = 600
        self.music = BackgroundMusic(self.root, open_source=open_source,
                                     open_stream=lambda rate, channels, step: self.stream)
        self.music.FADE_S = .05
        self.music.RESUME_DELAY_S = .05
        self.addCleanup(self.music.close)
        # a stored file (the upload itself is checked in test_upload_checks_the_file)
        (self.root / 'music-0123abcd.mp3').write_bytes(b'x')
        self.music.settings.update(file='music-0123abcd.mp3', file_name='nhac.mp3', duration=.6)

    def test_settings_are_checked_and_kept(self):
        with self.assertRaises(ValueError):
            validate(dict(volume=1.5))
        with self.assertRaises(ValueError):
            validate(dict(loop='yes'))
        value = self.music.configure(dict(enabled=True, volume=.5, loop=False, file='../evil.mp3'))
        self.assertEqual(value['settings']['file'], 'music-0123abcd.mp3')  # files change only by upload
        stored = json.loads((self.root / 'settings.json').read_text(encoding='utf-8'))
        self.assertEqual((stored['volume'], stored['loop']), (.5, False))
        again = BackgroundMusic(self.root)
        self.assertEqual((again.settings['volume'], again.settings['file']), (.5, 'music-0123abcd.mp3'))

    def test_loops_with_the_volume_and_fades_in(self):
        self.music.configure(dict(enabled=True, volume=.4, loop=True))
        self.music.start()
        self.assertTrue(wait(lambda: len(self.stream.samples()) > 3 * self.frames))  # played more than the file
        samples = self.stream.samples()
        self.assertLess(samples[0], .1)                       # fades in
        self.assertAlmostEqual(float(samples[-1]), .4, 3)     # then at the set volume
        self.assertEqual(self.music.snapshot()['state'], 'playing')
        self.assertEqual(len(self.sources), 1)                # the same file, rewound
        self.music.configure(dict(enabled=True, volume=.1, loop=True))
        self.assertTrue(wait(lambda: abs(float(self.stream.samples()[-1]) - .1) < 1e-3))  # volume at once

    def test_without_loop_it_stops_at_the_end(self):
        self.music.configure(dict(enabled=True, loop=False))
        self.music.start()
        self.assertTrue(wait(lambda: self.music.snapshot()['state'] == 'ended'))
        self.assertEqual(len(self.stream.samples()), self.frames)
        self.music.configure(dict(enabled=True, loop=True))  # loop back on: plays again
        self.assertTrue(wait(lambda: len(self.stream.samples()) > self.frames))

    def test_a_song_gift_pauses_then_resumes_where_it_was(self):
        self.frames = 100000
        self.music.configure(dict(enabled=True, volume=.5, loop=True))
        self.music.start()
        self.assertTrue(wait(lambda: len(self.stream.samples()) > 500))
        self.assertTrue(self.music.hold('song'))
        self.assertTrue(wait(lambda: self.music.snapshot()['state'] == 'paused'))
        before = len(self.stream.samples())
        self.assertLess(float(self.stream.samples()[-1]), .05)  # faded out, not cut
        time.sleep(.15)
        self.assertEqual(len(self.stream.samples()), before)      # silent while held
        self.assertFalse(self.stream.running)
        position = self.music.snapshot()['position']
        self.music.release('song')
        self.assertTrue(wait(lambda: len(self.stream.samples()) > before + 200))
        self.assertEqual(self.music.snapshot()['state'], 'playing')
        self.assertGreaterEqual(self.music.snapshot()['position'], position)  # same place, not the start
        self.assertEqual(len(self.sources), 1)

    def test_pause_on_song_can_be_switched_off(self):
        self.music.configure(dict(enabled=True, pause_on_song=False))
        self.assertFalse(self.music.hold('song'))
        self.assertFalse(self.music.held())

    def test_song_gift_turn_holds_the_music_until_song_and_motion_end(self):
        events = []
        live = SimpleNamespace(music=SimpleNamespace(hold=lambda reason: events.append('hold') or True,
                                                     release=lambda reason: events.append('release')))
        with patch.object(main, '_song_gift_turn', lambda *a: events.append('song') or ('replied', 'x')):
            self.assertEqual(main.song_gift_turn(None, None, None, live, {}, threading.Event()), ('replied', 'x'))
        self.assertEqual(events, ['hold', 'song', 'release'])

        def broken(*a):
            events.append('song')
            raise RuntimeError('loa lỗi')
        events.clear()
        with patch.object(main, '_song_gift_turn', broken), self.assertRaises(RuntimeError):
            main.song_gift_turn(None, None, None, live, {}, threading.Event())
        self.assertEqual(events, ['hold', 'song', 'release'])  # music comes back even after an error

    def test_upload_checks_the_file(self):
        with self.assertRaisesRegex(ValueError, 'Không đọc được'):
            self.music.put_file(b'not music at all', 'a.mp3')
        import soundfile
        wav = self.root / 'source.wav'
        soundfile.write(str(wav), np.zeros(800, dtype=np.float32), 8000)
        snapshot = self.music.put_file(wav.read_bytes(), 'Nhạc chill.wav')
        settings = snapshot['settings']
        self.assertEqual(settings['file_name'], 'Nhạc chill.wav')
        self.assertTrue(settings['file'].endswith('.wav'))
        self.assertAlmostEqual(settings['duration'], .1, 2)
        self.assertFalse((self.root / 'music-0123abcd.mp3').exists())  # the old file is removed
        self.music.clear_file()
        self.assertEqual(self.music.settings['file'], '')
        self.assertFalse((self.root / settings['file']).exists())


if __name__ == '__main__':
    unittest.main()
