"""Song gifts: four special TikTok gifts that make the avatar sing.

When one of these gifts arrives (a real GiftEvent or the labelled simulator), replies pause:
the AI thanks the viewer, plays the slot's MP3 on the same speaker as its voice and loops the
slot's VRMA until the song ends. The stage shows the four gifts (image, song name below).

Files live in ``data/song-gifts``: ``settings.json`` plus each slot's uploaded image, audio
and VRMA (``motion``: kept out of the AI's action list so normal replies never use a dance). A slot without an image uses the bundled picture ``avatar_web/song-gifts/<n>.svg``.
"""
import copy
import json
import math
from pathlib import Path
import re
import secrets
import threading
import unicodedata

ROOT = Path(__file__).resolve().parent
SLOTS = 4
IMAGE_MAX = 5 * 1024 * 1024
MOTION_MAX = 30 * 1024 * 1024
FILE_KINDS = ('image', 'audio', 'motion')
AUDIO_MAX = 40 * 1024 * 1024
AUDIO_LONGEST = 15 * 60          # seconds: longer files are refused
SONG_WAIT = 15 * 60              # a queued song still plays after waiting this long
DEFAULT_IMAGES = ('rosa', 'perfume', 'doughnut', 'hand-heart')

# Defaults for a new Vietnamese channel: neither 1-coin gifts (spam) nor expensive ones.
# 1 coin is about 250 VND, so the four cost about 2.500 / 5.000 / 7.500 / 25.000 VND.
# Matched by the gift name TikTok sends; set the Gift ID from "Quà đã ghi nhận" to be exact.
DEFAULT_SLOTS = (
    dict(gift_name='Rosa', label='Hoa hồng Rosa', coins=10, song='Bài hát số 1'),
    dict(gift_name='Perfume', label='Nước hoa', coins=20, song='Bài hát số 2'),
    dict(gift_name='Doughnut', label='Bánh donut', coins=30, song='Bài hát số 3'),
    dict(gift_name='Hand Heart', label='Tim bằng tay', coins=100, song='Bài hát số 4'),
)
SLOT_FIELDS = dict(enabled=True, gift_id=0, gift_name='', label='', coins=0, song='', action_id='',
                   volume=.8, max_seconds=0, image='', audio='', audio_name='', duration=0.,
                   motion='', motion_name='', goal=1)
GOAL_MAX = 100000
SOURCES = ('tiktok', 'simulation')  # progress kept apart: test gifts never fill a real goal
DEFAULTS = dict(enabled=True, show_overlay=True, lip_sync=True, max_queue=3,
                intro='Cảm ơn {viewer} đã tặng {gift}! Mình hát tặng bạn bài {song} nhé!')
IMAGE_TYPES = {'png': 'image/png', 'jpg': 'image/jpeg', 'gif': 'image/gif', 'webp': 'image/webp'}
DANCE_WORDS = ('dance', 'nhay', 'mua', 'hat', 'sing')


def fold(text):
    """Lower case, no accents, đ → d: 'Hand Heart' == 'hand  heart'."""
    text = unicodedata.normalize('NFD', str(text).casefold().replace('đ', 'd'))
    return ' '.join(''.join(c for c in text if unicodedata.category(c) != 'Mn').split())


def default_settings():
    slots = [dict(SLOT_FIELDS, **row) for row in DEFAULT_SLOTS]
    return dict(copy.deepcopy(DEFAULTS), slots=slots)


def _number(value, label, low, high, integer=False):
    if isinstance(value, bool):
        raise ValueError(label + ': cần là số.')
    try:
        value = float(value)
    except (TypeError, ValueError):
        raise ValueError(label + ': cần là số.') from None
    if not math.isfinite(value) or not low <= value <= high or (integer and not value.is_integer()):
        raise ValueError(f'{label}: cần {low}–{high}.')
    return int(value) if integer else value


def _text(value, label, limit, required=False):
    if not isinstance(value, str) or len(value) > limit:
        raise ValueError(f'{label}: tối đa {limit} ký tự.')
    value = value.strip()
    if required and not value:
        raise ValueError(label + ': không được để trống.')
    return value


def image_kind(data):
    if data[:8] == b'\x89PNG\r\n\x1a\n':
        return 'png'
    if data[:3] == b'\xff\xd8\xff':
        return 'jpg'
    if data[:6] in (b'GIF87a', b'GIF89a'):
        return 'gif'
    if data[:4] == b'RIFF' and data[8:12] == b'WEBP':
        return 'webp'
    return None


def audio_info(path):
    """(duration seconds, extension) of a decodable song, else ValueError."""
    import soundfile
    try:
        info = soundfile.info(str(path))
    except Exception:
        raise ValueError('Không đọc được tệp nhạc. Chọn MP3 (hoặc WAV, OGG, FLAC).') from None
    if info.samplerate <= 0 or info.channels <= 0 or not info.frames or info.frames < 0:
        raise ValueError('Tệp nhạc không có âm thanh.')
    duration = info.frames / info.samplerate
    if duration > AUDIO_LONGEST:
        raise ValueError('Bài hát tối đa 15 phút.')
    extension = {'MP3': 'mp3', 'WAV': 'wav', 'OGG': 'ogg', 'FLAC': 'flac'}.get(info.format)
    if extension is None:
        raise ValueError('Chỉ nhận MP3, WAV, OGG hoặc FLAC.')
    return round(duration, 2), extension


class SongGifts:
    def __init__(self, root, clock, lock=None):
        self.root = Path(root)
        self.path = self.root / 'settings.json'
        self.clock = clock
        self.lock = lock or threading.RLock()
        self.settings = default_settings()
        if self.path.exists():
            try:
                stored = json.loads(self.path.read_text(encoding='utf-8'))
                self.settings = self.validate(stored, stored)
            except (OSError, ValueError, TypeError, KeyError):
                pass
        self.playing = None
        # Gifts counted toward each slot's goal, per source; real progress survives a restart.
        self.progress = {source: [0] * SLOTS for source in SOURCES}
        self.backers = {source: [{} for _ in range(SLOTS)] for source in SOURCES}
        self.progress_path = self.root / 'progress.json'
        if self.progress_path.exists():
            try:
                stored = json.loads(self.progress_path.read_text(encoding='utf-8'))
                counts, backers = stored['counts'], stored['backers']
                if len(counts) == SLOTS and len(backers) == SLOTS:
                    self.progress['tiktok'] = [max(0, int(c)) for c in counts]
                    self.backers['tiktok'] = [{str(k)[:60]: int(v) for k, v in dict(b).items()} for b in backers]
            except (OSError, ValueError, TypeError, KeyError):
                pass

    # ---- settings -------------------------------------------------------------------------
    @staticmethod
    def validate(data, files=None):
        """Checked settings. File fields (image, audio, duration) come from ``files`` (the
        current settings), never from the browser."""
        if not isinstance(data, dict):
            raise ValueError('Cài đặt quà bài hát không hợp lệ.')
        out = {}
        for key in ('enabled', 'show_overlay', 'lip_sync'):
            value = data.get(key, DEFAULTS[key])
            if not isinstance(value, bool):
                raise ValueError(key + ': cần bật hoặc tắt.')
            out[key] = value
        out['max_queue'] = _number(data.get('max_queue', DEFAULTS['max_queue']), 'Số bài chờ tối đa', 1, 10, True)
        out['intro'] = _text(data.get('intro', DEFAULTS['intro']), 'Lời cảm ơn trước khi hát', 300)
        raw = data.get('slots')
        if not isinstance(raw, list) or len(raw) != SLOTS:
            raise ValueError(f'Cần đúng {SLOTS} ô quà bài hát.')
        current = (files or {}).get('slots') or default_settings()['slots']
        slots, keys = [], set()
        for index, item in enumerate(raw):
            if not isinstance(item, dict):
                raise ValueError('Mỗi ô quà cần là đối tượng.')
            name = f'Ô {index + 1}'
            enabled = item.get('enabled', True)
            if not isinstance(enabled, bool):
                raise ValueError(name + ': bật/tắt không hợp lệ.')
            slot = dict(enabled=enabled,
                        gift_id=_number(item.get('gift_id', 0) or 0, name + ' · Gift ID', 0, 2 ** 63 - 1, True),
                        gift_name=_text(item.get('gift_name', ''), name + ' · Tên quà TikTok', 100),
                        label=_text(item.get('label', ''), name + ' · Tên hiển thị', 60),
                        coins=_number(item.get('coins', 0) or 0, name + ' · Giá (xu)', 0, 1000000, True),
                        song=_text(item.get('song', ''), name + ' · Tên bài hát', 80, required=True),
                        action_id=_text(item.get('action_id', ''), name + ' · Động tác', 100),
                        volume=_number(item.get('volume', .8), name + ' · Âm lượng', 0, 1),
                        max_seconds=_number(item.get('max_seconds', 0) or 0, name + ' · Giới hạn thời lượng', 0, 900),
                        goal=_number(item.get('goal', 1) or 1, name + ' · Số quà cần nhận', 1, GOAL_MAX, True))
            if not slot['gift_id'] and not fold(slot['gift_name']):
                raise ValueError(name + ': nhập Gift ID hoặc tên quà TikTok.')
            for key in ([('id', slot['gift_id'])] if slot['gift_id'] else []) + (
                    [('name', fold(slot['gift_name']))] if fold(slot['gift_name']) else []):
                if key in keys:
                    raise ValueError(name + ': quà này đã dùng ở ô khác.')
                keys.add(key)
            old = current[index] if index < len(current) else {}
            for key in ('image', 'audio', 'audio_name', 'duration', 'motion', 'motion_name'):
                slot[key] = old.get(key, SLOT_FIELDS[key])
            slots.append(slot)
        out['slots'] = slots
        return out

    def _write(self, value):
        self.root.mkdir(parents=True, exist_ok=True)
        temp = self.path.with_suffix('.tmp')
        temp.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
        temp.replace(self.path)
        self.settings = value

    def configure(self, data):
        with self.lock:
            value = self.validate(data, self.settings)
            for index, (old, new) in enumerate(zip(self.settings['slots'], value['slots'])):
                if (old['gift_id'], fold(old['gift_name'])) != (new['gift_id'], fold(new['gift_name'])):
                    for source in SOURCES:  # another gift: its count starts over
                        self.progress[source][index] = 0
                        self.backers[source][index] = {}
            self._write(value)
            self._save_progress()
            return self.snapshot()

    # ---- goals ------------------------------------------------------------------------------
    def _save_progress(self):
        try:
            self.root.mkdir(parents=True, exist_ok=True)
            temp = self.progress_path.with_suffix('.tmp')
            temp.write_text(json.dumps(dict(counts=self.progress['tiktok'], backers=self.backers['tiktok']),
                                       ensure_ascii=False), encoding='utf-8')
            temp.replace(self.progress_path)
        except OSError:
            pass  # progress stays in memory

    @staticmethod
    def source_key(source):
        return 'simulation' if source == 'simulation' else 'tiktok'

    def count_gift(self, index, count, viewer, source, room):
        """Add ``count`` gifts to a slot's goal. Returns (songs to play, backers): with goal 1,
        one song per gift event as before; with a goal of N, one song each time N gifts are
        reached, at most ``room`` (free places in the song queue). Gifts beyond a full queue stay
        counted, so the goal completes with the next gift once there is room."""
        with self.lock:
            key = self.source_key(source)
            goal = self.settings['slots'][index]['goal']
            backers = self.backers[key][index]
            backers[viewer] = backers.get(viewer, 0) + count
            if goal == 1:
                times = 1 if room > 0 else 0
                self.progress[key][index] = 0
            else:
                self.progress[key][index] += count
                times = min(self.progress[key][index] // goal, max(0, room))
                self.progress[key][index] -= times * goal
            names = []
            if times:
                names = [name for name, _ in sorted(backers.items(), key=lambda item: -item[1])]
                left = self.progress[key][index]
                self.backers[key][index] = {viewer: left} if left else {}
            elif goal == 1:
                self.backers[key][index] = {}
            if key == 'tiktok':
                self._save_progress()
            return times, names

    def reset_progress(self, index=None, source='tiktok'):
        with self.lock:
            key = self.source_key(source)
            for slot in range(SLOTS) if index is None else [self._slot(index)[0]]:
                self.progress[key][slot] = 0
                self.backers[key][slot] = {}
            if key == 'tiktok':
                self._save_progress()

    def _progress_view(self, source):
        key = self.source_key(source)
        return [dict(count=self.progress[key][i], goal=slot['goal']) for i, slot in enumerate(self.settings['slots'])]

    def _slot(self, index):
        index = _number(index, 'Ô quà', 0, SLOTS - 1, True)
        return index, self.settings['slots'][index]

    def put_file(self, index, kind, data, filename=''):
        """Store an uploaded image, song or VRMA for one slot; the previous file is removed."""
        if kind not in FILE_KINDS:
            raise ValueError('Loại tệp không hợp lệ.')
        if kind == 'image':
            if not 0 < len(data) <= IMAGE_MAX:
                raise ValueError('Ảnh quà tối đa 5 MB.')
            extension = image_kind(data)
            if extension is None:
                raise ValueError('Ảnh quà cần là PNG, JPG, GIF hoặc WEBP.')
        elif kind == 'motion':
            if not 0 < len(data) <= MOTION_MAX:
                raise ValueError('VRMA tối đa 30 MB.')
            from avatar_actions import validate_motion
            try:
                validate_motion(data)
            except (ValueError, KeyError, TypeError, UnicodeDecodeError) as error:
                raise ValueError('VRMA không hợp lệ: ' + str(error)) from None
            extension = 'vrma'
        elif not 0 < len(data) <= AUDIO_MAX:
            raise ValueError('Tệp nhạc tối đa 40 MB.')
        with self.lock:
            index, _ = self._slot(index)
            self.root.mkdir(parents=True, exist_ok=True)
            temp = self.root / f'upload-{secrets.token_hex(6)}.tmp'
            temp.write_bytes(data)
            try:
                duration = 0
                if kind == 'audio':
                    duration, extension = audio_info(temp)
                target = self.root / f'slot{index + 1}-{kind}-{secrets.token_hex(4)}.{extension}'
                temp.replace(target)
            finally:
                temp.unlink(missing_ok=True)
            value = copy.deepcopy(self.settings)
            slot = value['slots'][index]
            old = slot[kind]
            slot[kind] = target.name
            if kind in ('audio', 'motion'):
                slot[kind + '_name'] = _text(Path(str(filename)).name[:100], 'Tên tệp', 100) or target.name
            if kind == 'audio':
                slot['duration'] = duration
            self._write(value)
            self._remove(old)
            return self.snapshot()

    def clear_file(self, index, kind):
        if kind not in FILE_KINDS:
            raise ValueError('Loại tệp không hợp lệ.')
        with self.lock:
            index, _ = self._slot(index)
            value = copy.deepcopy(self.settings)
            slot = value['slots'][index]
            old = slot[kind]
            slot[kind] = ''
            if kind == 'audio':
                slot['audio_name'], slot['duration'] = '', 0.
            if kind == 'motion':
                slot['motion_name'] = ''
            self._write(value)
            self._remove(old)
            return self.snapshot()

    def _remove(self, name):
        if name and name not in ((self.playing or {}).get('audio'), (self.playing or {}).get('motion')):
            try:
                (self.root / name).unlink(missing_ok=True)
            except OSError:
                pass  # still open elsewhere; a stray file is harmless

    def _file(self, name):
        if not name or not re.fullmatch(r'slot\d-(image|audio|motion)-[0-9a-f]{8}\.[a-z0-9]{2,4}', name):
            return None
        path = self.root / name
        return path if path.is_file() else None

    def audio_path(self, slot):
        return self._file(slot.get('audio', ''))

    def motion(self, index):
        """Path of a slot's own VRMA, or None."""
        with self.lock:
            index, slot = self._slot(index)
            return self._file(slot['motion'])

    def image(self, index):
        """(path, content type) of a slot's picture: the upload, else the bundled default."""
        with self.lock:
            index, slot = self._slot(index)
            path = self._file(slot['image'])
        if path is not None:
            return path, IMAGE_TYPES.get(path.suffix[1:], 'application/octet-stream')
        return ROOT / 'avatar_web/song-gifts' / (DEFAULT_IMAGES[index] + '.svg'), 'image/svg+xml'

    def image_url(self, index, slot):
        return f'/song-gift-image/{index}?v=' + (slot['image'] or 'default')

    # ---- gifts ------------------------------------------------------------------------------
    def match(self, gift_id, name):
        """A copy of the slot this gift opens (with ``index``), or None. A slot plays only
        while the feature is on, the slot is on and its song file exists."""
        with self.lock:
            if not self.settings['enabled']:
                return None
            folded = fold(name)
            for index, slot in enumerate(self.settings['slots']):
                hit = (slot['gift_id'] and slot['gift_id'] == gift_id) or (
                    not slot['gift_id'] and folded and fold(slot['gift_name']) == folded)
                if hit and slot['enabled'] and self.audio_path(slot):
                    return dict(copy.deepcopy(slot), index=index)
            return None

    def intro_text(self, row):
        song = row['_song']
        goal = song.get('goal', 1)
        values = dict(viewer=backers_text(row.get('_backers')) or row['viewer'], gift=song.get('label') or row['gift']['name'],
                      song=song['song'], count=goal if goal > 1 else row['gift']['count'], goal=goal)
        return re.sub(r'\{(viewer|gift|song|count|goal)\}', lambda m: str(values[m[1]]), self.settings['intro'])

    def start(self, row, seconds):
        with self.lock:
            song = row['_song']
            self.playing = dict(index=song['index'], song=song['song'], audio=song['audio'],
                                viewer=backers_text(row.get('_backers')) or row['viewer'],
                                motion=song.get('motion', ''),
                                started=self.clock(), duration=seconds, source=row.get('source', 'tiktok'))

    def stop(self):
        with self.lock:
            self.playing = None

    # ---- views ------------------------------------------------------------------------------
    def _playing_view(self):
        if not self.playing:
            return None
        play = self.playing
        return dict(index=play['index'], song=play['song'], viewer=play['viewer'], duration=play['duration'],
                    elapsed=round(min(play['duration'] or 1e9, self.clock() - play['started']), 1),
                    simulation=play['source'] == 'simulation')

    def snapshot(self, queued=0):
        with self.lock:
            value = copy.deepcopy(self.settings)
            for index, slot in enumerate(value['slots']):
                slot['image_url'] = self.image_url(index, slot)
                slot['ready'] = self.audio_path(slot) is not None
            return dict(settings=value, playing=self._playing_view(), queued=queued,
                        progress={source: self._progress_view(source) for source in SOURCES})

    def overlay(self, queued=0, source='tiktok'):
        """What the stage shows: the four gifts, the song playing and how many wait."""
        with self.lock:
            if not self.settings['enabled'] or not self.settings['show_overlay']:
                return None
            key = self.source_key(source)
            slots = [dict(index=index, song=slot['song'], label=slot['label'] or slot['gift_name'],
                          coins=slot['coins'], image=self.image_url(index, slot), goal=slot['goal'],
                          count=min(self.progress[key][index], slot['goal']))
                     for index, slot in enumerate(self.settings['slots']) if slot['enabled']]
            if not slots:
                return None
            return dict(slots=slots, playing=self._playing_view(), queued=queued)


def backers_text(names):
    """'An', 'An và Bình', 'An, Bình và Chi', 'An, Bình, Chi và 4 bạn khác'."""
    names = [n for n in (names or []) if n]
    if len(names) <= 1:
        return names[0] if names else ''
    if len(names) <= 3:
        return ', '.join(names[:-1]) + ' và ' + names[-1]
    return ', '.join(names[:3]) + f' và {len(names) - 3} bạn khác'


def dance_cue(slot, actions, seconds, songs=None):
    """The avatar cue for a song, looped for ``seconds``: the slot's own VRMA file, else the
    chosen action, else the first enabled action whose name sounds like dancing or singing.
    None: no VRMA available."""
    if songs is not None and slot.get('motion') and songs.motion(slot['index']) is not None:
        return dict(id='song-motion-' + str(slot['index']), name=slot.get('motion_name') or slot['song'],
                    emotion='happy', file=slot['motion'], url=f"/song-gift-motion/{slot['index']}.vrma?v={slot['motion']}",
                    loop=round(max(1., seconds), 1))
    rows = [row for row in actions.snapshot() if row['enabled'] and actions.file(row['id'])] if actions else []
    row = next((r for r in rows if slot.get('action_id') and r['id'] == slot['action_id']), None)
    if row is None:
        row = next((r for r in rows if any(word in fold(r['name']).split() or fold(r['name']).startswith(word)
                                           for word in DANCE_WORDS)), None)
    if row is None:
        return None
    return dict(row, emotion='happy', loop=round(max(1., seconds), 1))


# Common TikTok gifts for the test menu in Avatar 3D. Only Rose has an ID we know; the others
# use test IDs (990101+), so they hit the default gift rule unless a gift seen on LIVE
# (the catalog, real IDs) carries the same name.
COMMON_GIFTS = (('Rose', 1, '🌹', 5655), ('Finger Heart', 5, '🫰', 990101), ('Confetti', 100, '🎉', 990102),
                ('Corgi', 299, '🐶', 990103), ('Money Gun', 500, '💸', 990104), ('Galaxy', 1000, '🌌', 990105))


def gift_menu(songs, catalog):
    """Gifts the operator can click to receive as a test: the song gifts first (picture, song),
    then gifts already seen on LIVE (real IDs), then common gifts."""
    rows, names = [], set()
    with songs.lock:
        for index, slot in enumerate(songs.settings['slots']):
            if not slot['enabled']:
                continue
            name = slot['gift_name'] or slot['label'] or f'Quà bài hát {index + 1}'
            rows.append(dict(key=f'song-{index}', gift_id=slot['gift_id'] or 990001 + index, name=name,
                             label=slot['label'] or name, coins=slot['coins'], image=songs.image_url(index, slot),
                             song=slot['song'], ready=bool(songs.settings['enabled'] and songs.audio_path(slot)),
                             goal=slot['goal'], count=songs.progress['simulation'][index]))
            names.add(fold(name))
    for gift in catalog:
        if fold(gift['name']) not in names:
            rows.append(dict(key=f"seen-{gift['gift_id']}", gift_id=gift['gift_id'], name=gift['name'],
                             label=gift['name'], coins=gift['diamonds'], icon='🎁', seen=True))
            names.add(fold(gift['name']))
    for name, coins, icon, gift_id in COMMON_GIFTS:
        if fold(name) not in names:
            rows.append(dict(key='common-' + fold(name).replace(' ', '-'), gift_id=gift_id, name=name,
                             label=name, coins=coins, icon=icon))
    return rows
