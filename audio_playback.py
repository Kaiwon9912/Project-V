"""Continuous output stream with bounded producer prefetch and startup buffering."""
import queue
import threading
import time
import numpy as np
import sounddevice as sd


def play_stream(chunks, cancel, visual=None, on_start=None, *, finish_started=False, on_tail=None, tail_seconds=.45):
    """Play one text segment, optionally deferring cancellation after playback starts."""
    pending = queue.Queue(maxsize=64)
    stopped = threading.Event()
    started = threading.Event()
    produced = threading.Event()

    def cancelled():
        return not (finish_started and started.is_set()) and cancel.is_set()

    def put(value):
        while not stopped.is_set():
            try:
                pending.put(value, timeout=.05)
                return
            except queue.Full:
                pass
    def produce():
        try:
            for chunk in chunks:
                if stopped.is_set():
                    break
                put(chunk)
        except Exception as error:
            put(error)
        finally:
            put(None)
            produced.set()
    worker = threading.Thread(target=produce, daemon=True)
    worker.start()
    stream = None
    try:
        buffered, count, rate, ended = [], 0, None, False
        # Accumulate ~350 ms before starting; generation then overlaps playback.
        while not cancelled() and not ended and (rate is None or count < rate*.35):
            try:
                item = pending.get(timeout=.05)
            except queue.Empty:
                continue
            if item is None:
                ended = True
            elif isinstance(item, Exception):
                raise item
            else:
                rate = item.sample_rate
                buffered.append(item)
                count += len(item.audio_float_array)
        if cancelled() or not buffered:
            return False
        stream = sd.OutputStream(samplerate=rate, channels=1, dtype='float32',
                                 blocksize=max(1,int(rate*.02)))
        if cancelled():
            return False
        stream.start()
        if cancelled():
            return False
        started.set()
        if on_start:
            on_start()
        while not cancelled():
            if buffered:
                item = buffered.pop(0)
            elif ended:
                break
            else:
                try:
                    item = pending.get(timeout=.02)
                except queue.Empty:
                    continue
                if item is None:
                    ended = True
                    continue
                if isinstance(item, Exception):
                    raise item
            if item.sample_rate != rate:
                raise ValueError('Tần số âm thanh thay đổi giữa các gói')
            audio = np.asarray(item.audio_float_array, dtype=np.float32).reshape(-1)
            step = max(1,int(rate*.02))
            for offset in range(0,len(audio),step):
                if cancelled():
                    return False
                if (on_tail and not buffered and len(audio)-offset <= rate*tail_seconds
                        and (ended or (produced.is_set() and pending.qsize() == 1))):
                    on_tail()
                    on_tail = None
                stream.write(audio[offset:offset+step].reshape(-1,1))
                if visual:
                    latency = stream.latency
                    visual.schedule_output(audio[offset:offset+step],rate,time.monotonic()+float(latency))
        if cancelled():
            return False
        stream.stop() # Drain the final device buffer before reporting completion.
        return not cancelled()
    finally:
        stopped.set()
        if stream is not None:
            if cancelled():
                stream.abort()
            stream.close()
        if visual:
            visual.clear_output()
        worker.join(timeout=1)


def play_file(path, cancel, visual=None, on_start=None, *, volume=1., max_seconds=0, fade_seconds=2.,
              lip_scale=.6):
    """Play a song file (MP3/WAV/OGG/FLAC) on the default output, the speaker of the AI voice,
    so the stream's audio capture hears it. Stops at once when ``cancel`` is set. ``visual``
    gets a mono copy (× ``lip_scale``) for the avatar's mouth; ``max_seconds`` > 0 ends the
    song early with a fade. Returns True when the song played to its (limited) end."""
    import soundfile
    with soundfile.SoundFile(str(path)) as source:
        rate = source.samplerate
        channels = 2 if source.channels >= 2 else 1
        total = source.frames if source.frames and source.frames > 0 else None
        limit = int(max_seconds * rate) if max_seconds else None
        end = min(x for x in (total, limit) if x) if (total or limit) else None
        fade = max(1, int(fade_seconds * rate)) if limit and (total is None or limit < total) else 0
        step = max(1, int(rate * .02))
        if cancel.is_set():
            return False
        stream = sd.OutputStream(samplerate=rate, channels=channels, dtype='float32', blocksize=step)
        played = 0
        try:
            stream.start()
            if on_start:
                on_start()
            while not cancel.is_set() and (end is None or played < end):
                block = source.read(step * 5, dtype='float32', always_2d=True)
                if not len(block):
                    break
                if end is not None:
                    block = block[:end - played]
                block = block[:, :2] if channels == 2 else block.mean(axis=1, keepdims=True)
                gain = np.full(len(block), float(volume), dtype=np.float32)
                if fade:
                    position = np.arange(played, played + len(block))
                    gain *= np.clip((end - position) / fade, 0, 1).astype(np.float32)
                block = np.ascontiguousarray(block * gain[:, None])
                for offset in range(0, len(block), step):
                    if cancel.is_set():
                        break
                    part = block[offset:offset + step]
                    stream.write(part)
                    if visual:
                        visual.schedule_output(part.mean(axis=1) * lip_scale, rate,
                                               time.monotonic() + float(stream.latency))
                played += len(block)
            if cancel.is_set():
                return False
            stream.stop()
            return True
        finally:
            if cancel.is_set():
                stream.abort()
            stream.close()
            if visual:
                visual.clear_output()
