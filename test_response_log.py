import json
from pathlib import Path
import tempfile
import threading
import unittest
from unittest.mock import patch
import response_log as log


class ResponseLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(dir=Path.cwd());self.path=Path(self.tmp.name)/'responses.jsonl'
        self.patcher=patch.object(log,'LOG_PATH',self.path);self.patcher.start()
    def tearDown(self):self.patcher.stop();self.tmp.cleanup()
    def record(self,index,total=1000,model='a',status='completed',**extra):
        return dict(schema=1,id=str(index),started_at=f'2026-11-01T10:{index:02d}:00+00:00',total_ms=total,model=model,status=status,first_token_ms=100,input_chars=20,output_chars=30,revision='abc',**extra)
    def test_append_reload_and_broken_tail_recovery(self):
        log.append(self.record(0));original=self.path.read_bytes()
        with self.path.open('ab') as out:out.write(b'{broken')
        log.append(self.record(1))
        rows,invalid,total=log.read()
        self.assertEqual([r['id'] for r in rows],['0','1']);self.assertEqual(invalid,1);self.assertEqual(total,2)
        self.assertTrue(self.path.read_bytes().startswith(original))
        rows,_,_=log.read(since='2026-11-01T10:01:00+00:00');self.assertEqual(len(rows),1)
    def test_summary_excludes_interrupted_and_other_model(self):
        rows=[self.record(i,1000,speech_wall_ms=200) for i in range(10)]
        rows += [self.record(i,2000,speech_wall_ms=800) for i in range(10,20)]
        rows += [self.record(20,999999,status='interrupted')]
        text=log.overview(rows,10)
        self.assertIn('chậm hơn 100.0%',text);self.assertIn('tổng hợp + phát giọng tăng',text)
        self.assertIn('20 lượt hoàn tất',text)
        self.assertIn('Cần hơn',log.overview(rows+[self.record(21,100,model='b')]))
    def test_decorator_logs_errors_and_does_not_break_response_on_disk_failure(self):
        @log.logged_response
        def good(client,voice,memory,text,cancel):
            log.update(model='a',output_generated='Xin chào',first_token_ms=5)
            log.audio_started();return 123
        cancel=threading.Event()
        self.assertEqual(good(None,None,None,'Chào',cancel),123)
        rows,_,_=log.read();self.assertEqual(rows[0]['input'],'Chào');self.assertEqual(rows[0]['output_generated'],'Xin chào')
        self.assertIsNotNone(rows[0]['first_audio_ms']);self.assertEqual(rows[0]['status'],'completed')
        with patch.object(log,'append',side_effect=OSError('disk full')),patch('logging.Logger.warning'):
            self.assertEqual(good(None,None,None,'Chào',cancel),123)
        @log.logged_response
        def bad(*args):raise RuntimeError('test error')
        with self.assertRaises(RuntimeError):bad(None,None,None,'Input',cancel)
        self.assertEqual(log.read()[0][-1]['status'],'error')
    def test_ui_renders_persistent_history_and_summary(self):
        from desktop_ui import VoiceUI
        log.append(self.record(0))
        ui=VoiceUI();ui.root.withdraw()
        try:
            panel=ui.response_panel
            panel.render([self.record(0)],0,1,log.overview([self.record(0)]))
            self.assertEqual(len(panel.table.get_children()),1)
            self.assertIn('INPUT:',panel.detail.get('1.0','end'))
            self.assertIn('Cần hơn',panel.summary.get('1.0','end'))
        finally:ui.close()


if __name__=='__main__':unittest.main()
