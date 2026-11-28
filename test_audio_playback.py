import unittest
from unittest.mock import patch,Mock
from types import SimpleNamespace
import threading
import numpy as np
from audio_playback import play_stream
class PlaybackTests(unittest.TestCase):
    def test_visual_follows_device_blocks_and_latency(self):
        stream=Mock(latency=.03);visual=Mock()
        audio=np.ones(1600,dtype=np.float32)
        chunks=[SimpleNamespace(sample_rate=16000,audio_float_array=audio)]
        with patch('audio_playback.sd.OutputStream',return_value=stream),patch('audio_playback.time.monotonic',return_value=10.):
            self.assertTrue(play_stream(iter(chunks),threading.Event(),visual))
        self.assertEqual(visual.schedule_output.call_count,5)
        for call in visual.schedule_output.call_args_list:
            self.assertEqual(len(call.args[0]),320)
            self.assertAlmostEqual(call.args[2],10.03)
        visual.clear_output.assert_called_once()
    def test_one_stream_no_lost_samples(self):
        chunks=[SimpleNamespace(sample_rate=16000,audio_float_array=np.full(800,i,dtype=np.float32)) for i in range(12)]
        stream=Mock()
        with patch('audio_playback.sd.OutputStream',return_value=stream) as factory:
            self.assertTrue(play_stream(iter(chunks),threading.Event()))
        factory.assert_called_once()
        actual=np.concatenate([c.args[0].ravel() for c in stream.write.call_args_list])
        np.testing.assert_array_equal(actual,np.concatenate([c.audio_float_array for c in chunks]))
        stream.stop.assert_called_once()
    def test_cancel_aborts(self):
        cancel=threading.Event()
        stream=Mock()
        stream.write.side_effect=lambda data:cancel.set()
        chunks=[SimpleNamespace(sample_rate=16000,audio_float_array=np.ones(16000,dtype=np.float32))]
        with patch('audio_playback.sd.OutputStream',return_value=stream):
            self.assertFalse(play_stream(iter(chunks),cancel))
        stream.abort.assert_called_once()

    def test_finish_started_drains_audio_generated_after_cancel(self):
        cancel = threading.Event()
        stream = Mock()
        stream.write.side_effect = lambda data: cancel.set()
        first = np.ones(6400, dtype=np.float32)
        last = np.full(1600, 2, dtype=np.float32)

        def chunks():
            yield SimpleNamespace(sample_rate=16000, audio_float_array=first)
            if cancel.wait(timeout=2):
                yield SimpleNamespace(sample_rate=16000, audio_float_array=last)

        with patch('audio_playback.sd.OutputStream', return_value=stream):
            self.assertTrue(play_stream(chunks(), cancel, finish_started=True))
        actual = np.concatenate([call.args[0].ravel() for call in stream.write.call_args_list])
        np.testing.assert_array_equal(actual, np.concatenate([first, last]))
        stream.stop.assert_called_once()
        stream.abort.assert_not_called()

    def test_finish_started_still_skips_cancelled_audio(self):
        cancel = threading.Event()
        cancel.set()
        with patch('audio_playback.sd.OutputStream') as factory:
            self.assertFalse(play_stream(iter(()), cancel, finish_started=True))
        factory.assert_not_called()

    def test_tail_callback_fires_once_before_last_audio_block(self):
        stream = Mock()
        writes_at_tail = []
        chunk = SimpleNamespace(sample_rate=16000, audio_float_array=np.ones(3200))
        with patch('audio_playback.sd.OutputStream', return_value=stream):
            self.assertTrue(play_stream(iter([chunk]), threading.Event(),
                                        on_tail=lambda: writes_at_tail.append(stream.write.call_count)))
        self.assertEqual(len(writes_at_tail), 1)
        self.assertLess(writes_at_tail[0], stream.write.call_count)

if __name__=='__main__': unittest.main()
