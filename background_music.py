"""Background music for the LIVE room: one file, looped, with a volume that applies at once.

The music plays on the default output (the speaker of the AI voice, so the stream's audio
capture hears it) from its own thread. A song gift (the four VIP slots of ``song_gifts``)
holds it: the music fades out and pauses while the AI thanks the viewer, sings and dances,
and fades back in from the same place once the song turn is over. Song gifts queued back to
back keep it paused (``RESUME_DELAY_S``).

Files live in ``data/background-music``: ``settings.json`` and the uploaded file.
"""
import copy
import json
import math
from pathlib import Path
import re
import secrets
import threading
import time

FILE_MAX = 100 * 1024 * 1024
LONGEST = 6 * 3600  # seconds: a long mix is fine, a whole day is not
DEFAULTS = dict(enabled=False, loop=True, volume=.3, pause_on_song=True, file='', file_name='', duration=0.)
FILE_PATTERN = r'music-[0-9a-f]{8}\.(mp3|wav|ogg|flac)'


def music_info(path):
    """(duration seconds, extension) of a decodable music file, else ValueError."""
    import soundfile
    try:
        info = soundfile.info(str(path))
    except Exception:
        raise ValueError('Không đọc được tệp nhạc. Chọn MP3 (hoặc WAV, OGG, FLAC).') from None
    if info.samplerate <= 0 or info.channels <= 0 or not info.frames or info.frames < 0:
        raise ValueError('Tệp nhạc không có âm thanh.')
    duration = info.frames / info.samplerate
    if duration > LONGEST:
        raise ValueError('Nhạc nền tối đa 6 giờ.')
    extension = {'MP3': 'mp3', 'WAV': 'wav', 'OGG': 'ogg', 'FLAC': 'flac'}.get(info.format)
    if extension is None:
        raise ValueError('Chỉ nhận MP3, WAV, OGG hoặc FLAC.')
    return round(duration, 2), extension


def validate(data, current=None):
    """Settings from the control page. The file fields are kept from ``current`` (upload only)."""
    if not isinstance(data, dict):
        raise ValueError('Cài đặt nhạc nền cần là một đối tượng.')
    current = current or DEFAULTS
    value = {key: data.get(key, current.get(key, default)) for key, default in DEFAULTS.items()}
    for key in ('enabled', 'loop', 'pause_on_song'):
        if not isinstance(value[key], bool):
            raise ValueError('Các tùy chọn bật/tắt cần là true hoặc false.')
    volume = value['volume']
    if isinstance(volume, bool) or not isinstance(volume, (int, float)) or not math.isfinite(volume) \
            or not 0 <= volume <= 1:
        raise ValueError('Âm lượng nhạc nền cần từ 0 đến 100%.')
    value['volume'] = round(float(volume), 3)
    for key in ('file', 'file_name', 'duration'):
        value[key] = current.get(key, DEFAULTS[key])
    if value['file'] and not re.fullmatch(FILE_PATTERN, str(value['file'])):
        value.update(file='', file_name='', duration=0.)
    return value


def _sound_source(path):
    import soundfile
    return soundfile.SoundFile(str(path))


def _sound_stream(rate, channels, blocksize):
    import sounddevice
    return sounddevice.OutputStream(samplerate=rate, channels=channels, dtype='float32', blocksize=blocksize)


class BackgroundMusic:
    FADE_S = .8          # fade in/out and volume changes
    RESUME_DELAY_S = 1.5  # a song gift right after another keeps the music paused
    RETRY_S = 5.          # the output device failed: try again after this long

    def __init__(self, root, clock=time.monotonic, open_source=_sound_source, open_stream=_sound_stream):
        self.root = Path(root)
        self.path = self.root / 'settings.json'
        self.clock = clock
        self.open_source = open_source
        self.open_stream = open_stream
        self.lock = threading.RLock()
        self.settings = dict(DEFAULTS)
        if self.path.exists():
            try:
                stored = json.loads(self.path.read_text(encoding='utf-8'))
                self.settings = validate(stored, dict(DEFAULTS, **{k: stored.get(k, DEFAULTS[k])
                                                                    for k in ('file', 'file_name', 'duration')}))
            except (OSError, ValueError, TypeError):
                pass
        self.holds = set()
        self.released_at = float('-inf')
        self.state = 'stopped'  # stopped | no_file | playing | paused | ended | error
        self.error = ''
        self.position = 0.      # seconds into the file
        self.version = 0        # bumps when the file or the switch changes: the player restarts
        self.wake = threading.Event()
        self.closing = threading.Event()
        self.thread = None

    # ---- settings and files ---------------------------------------------------------------
    def _write(self, value):
        self.root.mkdir(parents=True, exist_ok=True)
        temporary = self.path.with_suffix('.tmp')
        temporary.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
        temporary.replace(self.path)
        restart = any(value[k] != self.settings[k] for k in ('enabled', 'file'))
        if value['file'] != self.settings['file']:
            self.position = 0.  # a new file starts from the beginning
        self.settings = value
        if restart:
            self.version += 1
        self.wake.set()

    def configure(self, data):
        with self.lock:
            self._write(validate(data, self.settings))
            return self.snapshot()

    def put_file(self, data, filename=''):
        if not 0 < len(data) <= FILE_MAX:
            raise ValueError('Tệp nhạc nền tối đa 100 MB.')
        self.root.mkdir(parents=True, exist_ok=True)
        temporary = self.root / f'upload-{secrets.token_hex(6)}.tmp'
        temporary.write_bytes(data)
        try:
            duration, extension = music_info(temporary)
            target = self.root / f'music-{secrets.token_hex(4)}.{extension}'
            temporary.replace(target)
        finally:
            temporary.unlink(missing_ok=True)
        name = Path(str(filename)).name.strip()[:100] or target.name
        with self.lock:
            old = self.settings['file']
            self._write(dict(self.settings, file=target.name, file_name=name, duration=duration))
            self._remove(old)
            return self.snapshot()

    def clear_file(self):
        with self.lock:
            old = self.settings['file']
            self._write(dict(self.settings, file='', file_name='', duration=0.))
            self._remove(old)
            return self.snapshot()

    def _remove(self, name):
        if not name:
            return
        try:
            (self.root / name).unlink(missing_ok=True)
        except OSError:
            pass  # still open by the player on Windows; tidied on the next start

    def file_path(self):
        name = self.settings['file']
        if not name or not re.fullmatch(FILE_PATTERN, name):
            return None
        path = self.root / name
        return path if path.is_file() else None

    def tidy(self):
        """Remove music files left behind (an old file the player still had open)."""
        if not self.root.is_dir():
            return
        for path in self.root.iterdir():
            if (re.fullmatch(FILE_PATTERN, path.name) and path.name != self.settings['file']) \
                    or path.suffix == '.tmp' and path.name.startswith('upload-'):
                try:
                    path.unlink()
                except OSError:
                    pass

    # ---- song gifts pause the music -------------------------------------------------------
    def hold(self, reason='song'):
        """Pause the music (with a fade) until ``release`` with the same reason."""
        with self.lock:
            if reason == 'song' and not self.settings['pause_on_song']:
                return False
            self.holds.add(reason)
        self.wake.set()
        return True

    def release(self, reason='song'):
        with self.lock:
            if reason in self.holds:
                self.holds.discard(reason)
                self.released_at = self.clock()
        self.wake.set()

    def held(self):
        with self.lock:
            return bool(self.holds) or self.clock() - self.released_at < self.RESUME_DELAY_S

    def snapshot(self):
        with self.lock:
            return dict(settings=dict(self.settings), state=self.state, error=self.error,
                        position=round(self.position, 1), held=sorted(self.holds))

    # ---- player ---------------------------------------------------------------------------
    def start(self):
        """Start the player thread (once). It follows the settings from then on."""
        with self.lock:
            self.tidy()
            if self.thread is None or not self.thread.is_alive():
                self.closing.clear()
                self.thread = threading.Thread(target=self._run, name='background-music', daemon=True)
                self.thread.start()

    def close(self, timeout=2.):
        self.closing.set()
        self.wake.set()
        thread = self.thread
        if thread is not None:
            thread.join(timeout)

    def _set(self, state, error=''):
        with self.lock:
            self.state, self.error = state, error

    def _wait(self, seconds):
        self.wake.wait(seconds)
        self.wake.clear()

    def _run(self):
        while not self.closing.is_set():
            with self.lock:
                version, enabled, path = self.version, self.settings['enabled'], self.file_path()
            if not enabled:
                self._set('stopped')
                self.position = 0.
                self._wait(1.)
                continue
            if path is None:
                self._set('no_file')
                self._wait(1.)
                continue
            try:
                self._play(path, version)
            except Exception as error:
                self._set('error', str(error)[:200])
                self._wait(self.RETRY_S)

    def _changed(self, version):
        with self.lock:
            return self.closing.is_set() or self.version != version

    def _play(self, path, version):
        import numpy as np
        source = self.open_source(path)
        try:
            rate = source.samplerate
            channels = 2 if source.channels >= 2 else 1
            step = max(1, int(rate * .02))
            start = int(self.position * rate)
            if start:
                source.seek(min(start, max(0, (source.frames or 1) - 1)))
            stream = self.open_stream(rate, channels, step)
            gain, running = 0., False
            per_sample = 1. / max(1., self.FADE_S * rate)
            played = start
            try:
                while not self._changed(version):
                    if self.held():
                        if running and gain > 0:
                            target = 0.  # fade out before pausing
                        else:
                            if running:
                                stream.stop()
                                running = False
                            self._set('paused')
                            self._wait(.1)
                            continue
                    else:
                        with self.lock:
                            target = float(self.settings['volume'])
                    if not running:
                        stream.start()
                        running = True
                        self._set('playing')
                    block = source.read(step * 5, dtype='float32', always_2d=True)
                    if not len(block):
                        with self.lock:
                            loop = self.settings['loop']
                        if loop:
                            source.seek(0)
                            played = 0
                            continue
                        if running:
                            stream.stop()
                            running = False
                        self.position = 0.
                        self._set('ended')
                        while not self._changed(version):  # until the switch, the file or loop changes
                            with self.lock:
                                if self.settings['loop']:
                                    break
                            self._wait(.5)
                        return
                    block = block[:, :2] if channels == 2 else block.mean(axis=1, keepdims=True)
                    count = len(block)
                    if gain == target:
                        ramp = np.full(count, gain, dtype=np.float32)
                    else:
                        delta = per_sample * count
                        end = min(target, gain + delta) if target > gain else max(target, gain - delta)
                        ramp = np.linspace(gain, end, count, dtype=np.float32)
                        gain = float(end)
                    stream.write(np.ascontiguousarray(block * ramp[:, None]))
                    played += count
                    self.position = played / rate
            finally:
                try:
                    if running:
                        stream.abort()
                finally:
                    stream.close()
        finally:
            source.close()
