import asyncio
import copy
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock,patch
from urllib.request import Request,urlopen
from urllib.error import HTTPError
from gift_interactions import GiftInteractions,DEFAULT_RULE,gift_claim_comment,gift_text
from tiktok_live import LiveComments


def event(count=1,ended=True,group=1,message='m1',streakable=True,recipient=None):
    return SimpleNamespace(user=SimpleNamespace(unique_id='sender',nickname='An'),
        gift=SimpleNamespace(id=123,name='Hoa thử',diamond_count=1,type=1 if streakable else 0),
        gift_id=123,repeat_count=count,repeat_end=int(ended),group_id=group,
        streaking=streakable and not ended,common=SimpleNamespace(msg_id=message),to_user=recipient)


class GiftTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(dir=Path.cwd());self.root=Path(self.folder.name);self.now=100.
        self.live=LiveComments(self.root/'live.json',clock=lambda:self.now);self.live.status='connected'
        self.gifts=self.live.gifts
    def tearDown(self):
        self.live.close()
        if self.live.thread:self.live.thread.join(5)
        self.folder.cleanup()
    def gift(self,**kwargs):return self.live.receive_gift_event(event(**kwargs),self.live.generation,'host')
    def test_comment_text_never_becomes_a_gift(self):
        for text in ('Đã gửi tặng Hoa thử','Tôi ĐÃ GỬI TẶNG Sư Tử','sent you a gift'):
            self.assertTrue(gift_claim_comment(text));self.live.receive('commenter'+str(len(self.live.comments)),'Khách',text)
        self.assertEqual(len(self.gifts.rows),0);self.assertFalse(self.gifts.pending)
        self.assertEqual(self.live.take()['kind'],'comment')
    def test_cumulative_combo_is_counted_once_at_end_and_deduplicated(self):
        self.gift(count=1,ended=False,message='step1');self.gift(count=3,ended=False,message='step2')
        self.assertEqual(len(self.gifts.rows),0);self.assertEqual(self.gifts.snapshot()['streaks'][0]['count'],3)
        self.gift(count=5,ended=True,message='end1');self.gift(count=5,ended=True,message='end-again')
        self.assertEqual(len(self.gifts.rows),1);self.assertEqual(self.gifts.total_count,5)
        self.assertEqual(self.gifts.rows[0]['gift']['count'],5);self.assertFalse(self.gifts.streaks)
    def test_non_combo_transactions_same_gift_id_remain_separate(self):
        self.gift(streakable=False,message='first');self.gift(streakable=False,message='second')
        self.gift(streakable=False,message='second')
        self.assertEqual(len(self.gifts.rows),2);self.assertEqual(self.gifts.total_count,2)
    def test_wrong_generation_source_and_other_recipient_are_rejected(self):
        self.assertIsNone(self.live.receive_gift_event(event(),-1,'host'))
        self.assertIsNone(self.gift(recipient=SimpleNamespace(unique_id='other_host')))
        self.assertFalse(self.gifts.rows)
        self.live.disconnect();self.live.simulator.inject_gift(dict(gift_id=123,name='Hoa giả',viewer='Khách',count=4,diamonds=1,combo=True))
        self.assertFalse(self.gifts.rows[0]['verified']);self.assertEqual(self.gifts.rows[0]['source'],'simulation')
        self.assertIsNone(self.live.receive_gift_event(event(),self.live.generation,'host'))
    def test_rules_threshold_cooldown_disabled_and_persistence(self):
        rule=dict(DEFAULT_RULE,gift_id=123,name='Hoa',min_count=3,cooldown=10)
        self.gifts.configure(dict(enabled=True,default=DEFAULT_RULE,rules=[rule]))
        self.gift(count=2,group=1);self.assertEqual(self.gifts.rows[-1]['state'],'ignored')
        self.gift(count=3,group=2);self.assertEqual(self.gifts.rows[-1]['state'],'queued')
        self.gift(count=4,group=3);self.assertEqual(self.gifts.rows[-1]['state'],'skipped')
        self.now+=11;self.gift(count=4,group=4);self.assertEqual(self.gifts.rows[-1]['state'],'queued')
        restored=GiftInteractions(self.gifts.path,lambda:self.now);self.assertEqual(restored.settings['rules'][0]['gift_id'],123)
        self.gifts.configure(dict(enabled=False));self.assertFalse(self.gifts.pending)
        self.gift(count=4,group=5);self.assertEqual(self.gifts.rows[-1]['state'],'ignored')
    def test_gifts_are_prioritized_but_stop_clears_pending(self):
        self.live.receive('commenter','Bình','Xin chào');self.live.next_reply=self.now+60
        self.gift();row=self.live.take();self.assertEqual(row['kind'],'gift');self.assertTrue(row['verified'])
        self.live.finish(row);self.gift(group=2,message='gift2');self.live.disconnect()
        self.assertFalse(self.gifts.pending);self.assertIsNone(self.live.take())
    def test_actual_sdk_streak_property_and_handler_registration(self):
        from TikTokLive.events import GiftEvent,ConnectEvent,CommentEvent
        from TikTokLive.proto.custom_proto import ExtendedGift,ExtendedUser
        gift=GiftEvent(gift_id=123,gift=ExtendedGift(id=123,name='Hoa SDK',type=1,diamond_count=1),
                       user=ExtendedUser(unique_id='sender',nickname='An'),repeat_count=3,repeat_end=0,group_id=9)
        self.assertTrue(gift.streaking);self.live.receive_gift_event(gift,self.live.generation,'host')
        self.assertFalse(self.gifts.rows)
        gift.repeat_end=1;self.live.receive_gift_event(gift,self.live.generation,'host')
        self.assertEqual(self.gifts.total_count,3)
        received=threading.Event()
        class Client:
            def __init__(self,**kwargs):self.handlers={};self.web=SimpleNamespace(close=self.close)
            def add_listener(self,kind,handler):self.handlers[kind]=handler
            async def start(self,**kwargs):return asyncio.create_task(self.run())
            async def run(self):
                await self.handlers[ConnectEvent](None)
                await self.handlers[CommentEvent](SimpleNamespace(user=SimpleNamespace(unique_id='c',nickname='C'),comment='Đã gửi tặng Hoa SDK',common=None))
                await self.handlers[GiftEvent](gift);received.set();await asyncio.Event().wait()
            async def disconnect(self):pass
            async def close(self):pass
        self.live.disconnect();self.live.client_factory=Client;self.live.configure(dict(username='host'));self.live.connect()
        self.assertTrue(received.wait(5));self.assertEqual(len(self.live.comments),1);self.assertEqual(len(self.gifts.rows),1)
    def test_http_test_cannot_claim_real_gift_and_action_allowlist(self):
        from avatar_3d import AvatarServer
        self.live.status='disconnected';server=AvatarServer(SimpleNamespace(live_comments=self.live,emit=Mock()),root=self.root)
        base=f'http://127.0.0.1:{server.http.server_port}'
        def request(data=None,token=True):
            headers={'Origin':base};body=json.dumps(data).encode() if data else None
            if token:headers['X-Avatar-Token']=server.token
            with urlopen(Request(base+'/api/gifts',headers=headers,data=body),timeout=3) as r:return json.load(r)
        try:
            with self.assertRaises(HTTPError):request(token=False)
            settings=copy.deepcopy(self.gifts.settings);settings['default']['action_id']='missing'
            with self.assertRaises(HTTPError):request(dict(action='save',settings=settings))
            data=request(dict(action='test',gift=dict(gift_id=123,name='Quà thử',viewer='Test',count=5,diamonds=1,combo=True,source='tiktok',verified=True)))
            self.assertEqual(len(data['events']),1);self.assertFalse(data['events'][0]['verified']);self.assertEqual(data['total_count'],5)
        finally:server.close()


class ReactionTests(unittest.TestCase):
    def test_ai_gift_keeps_forced_cue_despite_model_action(self):
        import main
        from conversation import Memory
        class Client:
            def show(self,model):return dict(capabilities=[])
            def chat(self,**kwargs):
                self.messages=kwargs['messages']
                yield dict(message=dict(content='(Angry, Neutral) Cảm ơn bạn đã tặng quà.'))
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            memory=Memory(Path(folder)/'memory.db');client=Client()
            row=dict(id='gift1',kind='gift',source='simulation',viewer='An',comment='5 × Hoa',gift=dict(name='Hoa',gift_id=123,count=5,diamonds=1,total_diamonds=5),_rule=dict(DEFAULT_RULE,mode='ai'))
            cue=dict(id=None,name='Quà tặng',emotion='happy')
            try:
                with patch('main.UI',None),patch('main.ACTION_SETTINGS',None),patch('main.notify'),patch('main.speak',return_value=True) as speak,patch('response_log.LOG_PATH',Path(folder)/'responses.jsonl'):
                    main.respond(client,None,memory,row['comment'],threading.Event(),live_comment=row,forced_cue=cue)
                self.assertEqual(speak.call_args.args[3]['emotion'],'happy')
                self.assertIn('"event_type": "gift"',client.messages[-1]['content'])
                self.assertIn('"source": "simulation"',client.messages[-1]['content'])
            finally:memory.db.close()
    def test_silent_mode_dispatches_cue_and_can_be_cancelled(self):
        import main
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            cancel=threading.Event();cue=dict(id=None,name='Quà',emotion='happy')
            row=dict(id='silent',kind='gift',viewer='An',comment='Hoa',source='simulation',gift={})
            def notify(kind,value):
                if kind=='avatar_action':cancel.set()
            with patch('main.notify',side_effect=notify) as emitted,patch('main.speak') as speak,patch('response_log.LOG_PATH',Path(folder)/'responses.jsonl'):
                main.scripted_live_response(None,None,Mock(),'',cancel,row,cue,30)
                speak.assert_not_called()
                self.assertTrue(any(call.args[0]=='avatar_action' for call in emitted.call_args_list))
    def test_fake_claim_uses_comment_response_not_gift_or_ai_action(self):
        import main
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            live=LiveComments(Path(folder)/'live.json');live.status='connected';live.receive('c','An','Đã gửi tặng Hoa thử')
            with patch('main.notify'),patch('main.speak',return_value=True),patch('main.respond') as ai,patch('main.gift_cue') as cue,patch('main.scripted_live_response') as script:
                main.answer_live_comment(Mock(),Mock(),Mock(),live,threading.Event(),threading.Lock())
                ai.assert_not_called();cue.assert_not_called();self.assertEqual(script.call_args.args[5]['kind'],'comment')
    def test_gift_template_and_ai_bind_configured_emotion(self):
        import main
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            live=LiveComments(Path(folder)/'live.json')
            for mode in ('template','ai'):
                live.disconnect();live.gifts.configure(dict(default=dict(DEFAULT_RULE,mode=mode,emotion='surprised')))
                live.simulator.inject_gift(dict(gift_id=123,name='Hoa thử',viewer='An',count=5,diamonds=1))
                with patch('main.notify'),patch('main.ACTION_SETTINGS',None),patch('main.UI',None),patch('main.respond') as ai,patch('main.scripted_live_response') as script:
                    main.answer_live_comment(Mock(),Mock(),Mock(),live,threading.Event(),threading.Lock())
                    if mode=='template':
                        self.assertIn('5 Hoa thử',script.call_args.args[3]);self.assertEqual(script.call_args.args[6]['emotion'],'surprised');ai.assert_not_called()
                    else:
                        self.assertEqual(ai.call_args.kwargs['forced_cue']['emotion'],'surprised');script.assert_not_called()
    def test_template_substitution_is_single_pass_and_validation(self):
        row=dict(viewer='{gift}',gift=dict(name='Hoa',count=2,gift_id=123,total_diamonds=2),_rule=dict(DEFAULT_RULE))
        self.assertIn('{gift} đã tặng 2 Hoa',gift_text(row))
        with self.assertRaises(ValueError):GiftInteractions.validate(dict(rules=[dict(DEFAULT_RULE,gift_id=1),dict(DEFAULT_RULE,gift_id=1)]))


if __name__=='__main__':unittest.main()
