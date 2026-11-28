"""Startup uses output audio only and never opens an input device."""
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,call,patch
import main
from startup_state import StartupProgress,StartupCancelled

class StartupTests(unittest.TestCase):
    def run_fake(self,*,failure=None,cancel_after_tts=False,missing=False,text=None):
        folder=tempfile.TemporaryDirectory(dir=Path.cwd());self.addCleanup(folder.cleanup)
        cancel,shutdown=threading.Event(),threading.Event();events=[]
        ui=SimpleNamespace(chat_settings=Mock(snapshot=Mock(return_value=dict(source='ollama',model='test:latest',role='',style='',local_path=''))),context_settings=Mock(),action_settings=Mock(),voice_settings=Mock(),history_gate=threading.Lock(),voice_commands=__import__('queue').Queue())
        client=Mock();client.list.return_value=SimpleNamespace(models=[] if missing else [SimpleNamespace(model='test:latest')]);client.show.return_value={'capabilities':[]}
        voice=SimpleNamespace(active_device='cpu',warning='',names=lambda:['maichi'],engine=SimpleNamespace(sample_rate=48000))
        def tts(*args):
            events.append(('tts_loaded',None))
            if cancel_after_tts:shutdown.set()
            if failure=='tts':raise RuntimeError('TTS failed')
            return voice
        def output(**kwargs):
            self.assertEqual(kwargs,dict(kind='output'));events.append(('output_checked',None));return dict(name='Test speaker')
        def emit(kind,value):
            events.append((kind,value))
            if kind=='ready':
                if text is None:shutdown.set()
                else:ui.voice_commands.put(('correct',text))
        def reply(*args,**kwargs):shutdown.set()
        with patch.multiple(main,CHAT_SETTINGS=None,ACTION_SETTINGS=None,CONTEXT_SETTINGS=None,CHAT_THINK=None,_thinking_cache={}),patch.object(main,'ROOT',Path(folder.name)),patch.object(main,'UI',ui),patch.object(main,'notify',side_effect=emit),patch('voice_engine.ZeroVoice',side_effect=tts) as load,patch('ollama.Client',return_value=client),patch.object(main.sd,'InputStream',side_effect=AssertionError('Input must never be opened')) as input_stream,patch.object(main.sd,'query_devices',side_effect=output),patch.object(main.sd,'stop'),patch.object(main.sd,'check_output_settings',side_effect=RuntimeError('No output') if failure=='output' else None),patch('main.respond',side_effect=reply) as respond,patch('logging.Logger.exception'),patch.dict('os.environ',{'VOICE_INPUT_DEVICE':'nonexistent-input-device'}):
            main.main(cancel,shutdown)
            input_stream.assert_not_called()
        return events,client,load,respond,cancel,shutdown
    def test_ready_after_models_and_output_check_with_no_input(self):
        events,client,_,_,cancel,shutdown=self.run_fake();kinds=[k for k,v in events]
        self.assertLess(kinds.index('output_checked'),kinds.index('ready'));self.assertIn('history',kinds);self.assertEqual(kinds.count('ready'),1)
        ready=next(v for k,v in events if k=='ready');self.assertNotIn('mic',ready);self.assertNotIn('whisper',ready)
        # M10: loaded with KEEP_ALIVE (-1: kept while the app runs), unloaded on exit.
        self.assertEqual(client.generate.call_args_list[0],call(model='test:latest',prompt='',stream=False,keep_alive=main.KEEP_ALIVE,options={'num_ctx':main.LIVE_NUM_CTX}))
        if main.KEEP_ALIVE==-1:self.assertEqual(client.generate.call_args_list[-1],call(model='test:latest',prompt='',stream=False,keep_alive=0))
        self.assertTrue(cancel.is_set());self.assertTrue(shutdown.is_set());self.assertTrue(client.close.called)
    def test_typed_message_reaches_responder_without_audio_input(self):
        events,_,_,respond,_,_=self.run_fake(text='Chào bạn');self.assertEqual(respond.call_args.args[3],'Chào bạn');self.assertIn(('user','Chào bạn'),events)
    def test_cancel_after_tts_never_connects_model(self):
        events,client,_,_,_,_=self.run_fake(cancel_after_tts=True)
        self.assertIn('startup_cancelled',[k for k,v in events]);client.generate.assert_not_called();self.assertNotIn('ready',[k for k,v in events])
    def test_output_failure_never_reports_ready(self):
        events,client,_,_,_,_=self.run_fake(failure='output');self.assertNotIn('ready',[k for k,v in events])
        error=next(v for k,v in events if k=='startup_failed');self.assertEqual(error['stage'],'audio');self.assertTrue(client.close.called)
    def test_tts_failure_or_missing_model_never_reports_ready(self):
        for options,stage in ((dict(failure='tts'),'tts'),(dict(missing=True),'ollama')):
            events,client,_,_,_,_=self.run_fake(**options);self.assertNotIn('ready',[k for k,v in events]);self.assertEqual(next(v for k,v in events if k=='startup_failed')['stage'],stage);client.generate.assert_not_called()
    def test_progress_checkpoint_does_not_announce_fake_stage(self):
        shutdown=threading.Event();events=[];progress=StartupProgress(lambda *args:events.append(args),shutdown);progress.step('first','First',10);shutdown.set()
        with self.assertRaises(StartupCancelled):progress.step('later','Later',80)
        self.assertEqual([v['stage'] for k,v in events if k=='startup'],['first'])

if __name__=='__main__':unittest.main()
