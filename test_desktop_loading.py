"""Lifecycle UI tests without model downloads, microphone capture or real audio."""
import threading
import time
import unittest
from desktop_ui import VoiceUI

class DesktopLoadingTests(unittest.TestCase):
    def setUp(self):
        self.ui=VoiceUI()
        self.ui.root.withdraw()
    def tearDown(self):
        if not self.ui.closed:self.ui.close()
        worker=self.ui._worker
        if worker is not None:worker.join(timeout=2)
    def pump(self,seconds=.05):
        end=time.monotonic()+seconds
        while time.monotonic()<end and not self.ui.closed:
            self.ui.root.update()
            time.sleep(.01)
    def test_opening_waits_for_ready_then_reveals_workspace(self):
        self.assertFalse(self.ui.is_ready)
        self.assertTrue(self.ui.loading_view.visible)
        self.ui.process_event('startup',dict(stage='tts',label='Đang nạp ZeroTTS',progress=12))
        self.assertFalse(self.ui.is_ready)
        self.assertTrue(self.ui.loading_view.visible)
        self.ui.process_event('ready',dict(llm='test-model:latest',tts='ZeroTTS',device='cpu'))
        self.pump(.45)
        self.assertTrue(self.ui.is_ready)
        self.assertFalse(self.ui.loading_view.visible)
        self.assertIn('test-model',self.ui.model_text.get())
        self.assertIn('CPU',self.ui.voice_text.get())
    def test_failure_keeps_settings_and_retry_available(self):
        self.ui.process_event('startup_failed',dict(stage='tts',error='Không tìm thấy model thử nghiệm'))
        self.pump()
        self.assertFalse(self.ui.is_ready)
        self.assertTrue(self.ui.loading_view.visible)
        self.assertTrue(self.ui.loading_view.failed)
        self.assertIn('Không tìm thấy',self.ui.loading_view.detail.get())
        self.assertEqual(str(self.ui.loading_view.retry_button.cget('state')),'normal')
        self.assertTrue(self.ui.loading_view.settings_button.winfo_exists())
    def test_no_duplicate_worker_and_close_requests_cancellation(self):
        started=threading.Event()
        calls=[]
        def engine(cancel,shutdown):
            calls.append((cancel,shutdown));started.set();shutdown.wait(2)
        self.assertTrue(self.ui.start_engine(engine))
        self.assertTrue(started.wait(1))
        self.assertFalse(self.ui.start_engine(engine))
        self.assertFalse(self.ui.retry_startup())
        self.assertEqual(len(calls),1)
        self.ui.close()
        self.ui._worker.join(timeout=2)
        self.assertTrue(calls[0][0].is_set())
        self.assertTrue(calls[0][1].is_set())
        self.assertFalse(self.ui._worker.is_alive())
    def test_retry_discards_previous_worker_events(self):
        started=threading.Event()
        def engine(cancel,shutdown):
            started.set();shutdown.wait(2)
        self.ui.emit('ready',dict(llm='stale-model'))
        self.ui.emit('startup_failed',dict(error='stale failure'))
        self.assertTrue(self.ui.start_engine(engine))
        self.assertTrue(started.wait(1))
        self.assertTrue(self.ui.events.empty())
        self.assertFalse(self.ui.is_ready)
        self.assertFalse(self.ui.loading_view.failed)
    def test_cancelled_opening_cannot_be_revealed_by_late_ready(self):
        self.ui.cancel_startup()
        self.ui.process_event('ready',dict(llm='late-model',device='cpu'))
        self.pump(.4)
        self.assertFalse(self.ui.is_ready)
        self.assertTrue(self.ui.loading_view.visible)

    def test_retry_discards_stale_ready_and_preserves_one_engine(self):
        started=threading.Event()
        self.ui.emit('ready',dict(llm='stale'))
        self.ui.emit('history',[dict(role='user',content='stale')])
        def engine(cancel,shutdown):
            started.set();shutdown.wait(2)
        self.assertTrue(self.ui.start_engine(engine))
        self.assertTrue(started.wait(1))
        self.ui.tick();self.pump(.06)
        self.assertFalse(self.ui.is_ready)
        self.assertNotIn('stale',self.ui.chat.get('1.0','end'))
        self.assertTrue(self.ui.loading_view.visible)

if __name__=='__main__':unittest.main()
