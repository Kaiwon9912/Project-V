import tempfile
import threading
import unittest
from pathlib import Path
from datetime import datetime
from types import SimpleNamespace
from unittest.mock import Mock, patch
import numpy as np
from interaction import InteractionPolicy, InteractionSettings
from conversation import Memory
from context_time import VN
from audio_playback import play_stream


class InteractionTests(unittest.TestCase):
    def test_proactive_respects_conversation_quiet_busy_and_one_shot(self):
        policy=InteractionPolicy();settings=dict(InteractionSettings.DEFAULTS,proactive=True)
        now=policy.last_activity+1000
        self.assertFalse(policy.should_nudge(settings,10,now=now))
        policy.activity(user=True);now=policy.last_activity+1000
        self.assertTrue(policy.should_nudge(settings,10,now=now))
        for hour in (22,23,0,7):self.assertFalse(policy.should_nudge(settings,hour,now=now))
        self.assertFalse(policy.should_nudge(settings,10,busy=True,now=now))
        policy.nudged();self.assertFalse(policy.should_nudge(settings,10,now=now+10000))
        policy.activity(user=True)
        self.assertFalse(policy.should_nudge(settings,10,now=policy.last_nudge+100))

    def test_settings_persist_and_validate(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            path=Path(folder)/'settings.json';settings=InteractionSettings(path)
            self.assertFalse(settings.snapshot()['proactive'])
            value=dict(settings.snapshot(),proactive=True,idle_seconds=90)
            settings.save(value);self.assertEqual(InteractionSettings(path).snapshot(),value)
            with self.assertRaises(ValueError):settings.save(dict(value,idle_seconds=0))

    def test_edit_delete_memories_updates_search_without_rewriting_history(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            memory=Memory(Path(folder)/'db')
            try:
                memory.add('user','Tôi thích cà phê');memory.remember('Tôi thích cà phê')
                rowid=memory.list_memories()[0][0]
                memory.edit_memory(rowid,'Tôi thích trà sen')
                self.assertIn('trà sen',memory.recall('trà sen'))
                self.assertFalse(memory.db.execute("SELECT rowid FROM memories_fts WHERE memories_fts MATCH '"+'"cà phê"'+"'").fetchall())
                memory.delete_memory(rowid)
                self.assertEqual(memory.recall('trà sen'),'')
                self.assertEqual(memory.recent()[0]['content'],'Tôi thích cà phê')
            finally:memory.db.close()

    def test_temporal_sources_exact_role_date_and_empty_range(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            memory=Memory(Path(folder)/'db')
            try:
                with memory.db:
                    memory.db.execute("INSERT INTO history(role,content,created_at) VALUES ('user','Học Python','2026-10-31 03:00:00')")
                    memory.db.execute("INSERT INTO history(role,content,created_at) VALUES ('assistant','Câu trả lời','2026-10-31 03:00:01')")
                ctx=memory.build_context('Trợ lý','Hôm qua anh đã hỏi gì?',now=datetime(2026,11,1,10,tzinfo=VN))
                self.assertIn('Học Python',ctx[0]['content']);self.assertNotIn('Câu trả lời',ctx[0]['content'])
                self.assertEqual(memory.last_sources,[dict(id=1,role='user',date='2026-10-31 10:00:00 +0700')])
                memory.build_context('Trợ lý','Ngày 20/10/2026 tôi đã hỏi gì?',now=datetime(2026,11,1,10,tzinfo=VN))
                self.assertEqual(memory.last_sources,[])
            finally:memory.db.close()

    def test_cue_only_after_output_start_and_not_when_cancelled(self):
        cancel=threading.Event();order=[];stream=Mock()
        stream.start.side_effect=lambda:order.append('start')
        stream.write.side_effect=lambda data:order.append('audio')
        chunks=[SimpleNamespace(sample_rate=16000,audio_float_array=np.ones(800,dtype=np.float32))]
        with patch('audio_playback.sd.OutputStream',return_value=stream):
            self.assertTrue(play_stream(iter(chunks),cancel,on_start=lambda:order.append('cue')))
            self.assertEqual(order[:3],['start','cue','audio'])
            cancel.set();cue=Mock();play_stream(iter(chunks),cancel,on_start=cue);cue.assert_not_called()

    def test_proactive_does_not_store_synthetic_user_message(self):
        import main
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            memory=Memory(Path(folder)/'db');client=Mock()
            client.chat.return_value=iter([{'message':{'content':'Bạn muốn tiếp tục không?'}}])
            try:
                with patch('response_log.LOG_PATH',Path(folder)/'responses.jsonl'),patch.object(main,'speak',return_value=True),patch.object(main,'notify'),patch.object(main,'CHAT_SETTINGS',None),patch.object(main,'CONTEXT_SETTINGS',None),patch.object(main,'ACTION_SETTINGS',None):
                    # Use a generator with close(), matching Ollama's streaming API.
                    client.chat.return_value=(x for x in client.chat.return_value)
                    main.respond(client,None,memory,'Lời nhắc nội bộ',threading.Event(),proactive=True)
                self.assertEqual([r['role'] for r in memory.recent()],['assistant'])
            finally:memory.db.close()


if __name__=='__main__':unittest.main()

