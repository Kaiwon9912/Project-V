import copy
import json
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError
from comment_simulator import OPTIONS, ScenarioStore, validate, compile_plan, examples
from tiktok_live import LiveComments


def scenario():
    return dict(version=1,name='Thử tiếng Việt',description='Một nhóm và một mốc sau',
        options=dict(OPTIONS,reply_interval=0),users=[dict(id='an',name='An',comments=['Chào bạn!']),dict(id='mai',name='Mai')],
        events=[dict(at=0,user='an',comments=['Xin chào {name} #{index}'],count=3,spacing=0,enabled=True),
                dict(at=10,user='mai',comments=['Hẹn gặp lại {cycle}'],count=1,spacing=0,enabled=True)])


class SimulationTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(dir=Path.cwd());self.root=Path(self.folder.name);self.now=100.
        self.live=LiveComments(self.root/'live.json',clock=lambda:self.now);self.sim=self.live.simulator
    def tearDown(self):
        self.live.close()
        if self.sim.thread:self.sim.thread.join(2)
        self.folder.cleanup()
    def test_burst_timeline_pause_step_and_resume(self):
        self.sim.start(scenario(),background=False);self.sim.tick()
        self.assertEqual(len(self.live.comments),3)
        self.assertEqual(len(self.live.pending),3)
        self.assertEqual(self.live.comments[1]['comment'],'Xin chào An #2')
        self.now+=2;self.sim.pause();self.now+=50;self.sim.tick()
        self.assertEqual(self.sim.snapshot()['elapsed'],2)
        self.assertIsNone(self.live.take())
        self.sim.step()
        self.assertEqual(self.sim.phase,'finished')
        self.assertEqual(len(self.live.comments),4)
        self.assertEqual(self.live.comments[-1]['viewer'],'Mai')
        self.assertIsNotNone(self.live.take())
    def test_speed_delay_repeat_determinism_and_placeholders(self):
        data=scenario();data['options'].update(speed=2,start_delay=4,repeat=2,repeat_gap=5)
        plan=compile_plan(validate(data));self.assertEqual([r['at'] for r in plan],[4,4,4,14,19,19,19,29])
        self.assertEqual(plan[-1]['comment'],'Hẹn gặp lại 2')
        self.sim.start(data,background=False);self.now+=1;self.sim.tick();self.assertEqual(self.sim.cursor,0)
        self.now+=1;self.sim.tick();self.assertEqual(self.sim.cursor,3)
        data['options']['jitter']=2;data['events'][0]['user']='*'
        self.assertEqual(compile_plan(validate(data)),compile_plan(validate(data)))
        changed=copy.deepcopy(data);changed['options']['seed']=99
        self.assertNotEqual(compile_plan(validate(data)),compile_plan(validate(changed)))
    def test_resume_freezes_virtual_time_and_stale_comments_expire(self):
        self.sim.start(scenario(),background=False);self.now+=1;self.sim.pause();self.now+=20
        self.sim.resume();self.now+=2;self.sim.tick();self.assertEqual(self.sim.snapshot()['elapsed'],3)
        self.assertEqual(self.sim.cursor,3)
        self.now+=200;self.sim.tick()
        row=self.live.take();self.assertEqual(row['viewer'],'Mai')
        self.assertEqual(self.live.skipped,3)
    def test_source_isolation_overflow_and_stop_invalidate_reply(self):
        data=scenario();data['options'].update(queue_limit=2,overflow='drop_oldest',read_comment=False)
        self.sim.start(data,background=False);self.sim.tick()
        self.assertEqual(self.live.skipped,1);self.assertEqual(len(self.live.pending),2)
        self.assertIsNone(self.live.receive('real','Real','Should not mix'))
        self.assertEqual(self.live.snapshot()['settings']['interval'],10)
        self.assertEqual(self.live.snapshot()['reply_settings']['interval'],0)
        row=self.live.take();self.assertEqual(row['source'],'simulation')
        self.sim.stop();self.assertFalse(self.live.valid(row));self.assertFalse(self.live.pending)
        self.live.finish(row,'interrupted')
        self.assertEqual(self.live.status,'disconnected')
    def test_manual_injection_needs_no_username_or_client(self):
        self.sim.inject('Khách thử','Xin chào',5)
        self.assertEqual(len(self.live.comments),5)
        self.assertEqual(self.live.source,'simulation');self.assertIsNone(self.live.thread)
        self.assertEqual(self.sim.snapshot()['emitted'],5)
        self.sim.stop();self.live.status='connected';self.live.source='tiktok'
        with self.assertRaises(ValueError):self.sim.start(scenario(),background=False)
    def test_store_multiple_json_roundtrip_and_path_validation(self):
        store=self.sim.store;self.assertEqual(len(store.list()),6)
        first=store.save(scenario());second=store.save(dict(scenario(),name='Một bản khác'))
        self.assertNotEqual(first['id'],second['id'])
        exported=json.loads(json.dumps(first,ensure_ascii=False))
        self.assertEqual(store.load(first['id']),exported)
        restored=ScenarioStore(store.root);self.assertEqual(len(restored.list()),8)
        with self.assertRaises(ValueError):store.load('../outside')
        store.delete(first['id']);self.assertEqual(len(store.list()),7)
    def test_validation_and_all_built_in_scripts(self):
        for data in examples():self.assertTrue(compile_plan(validate(data)))
        for edit in [lambda s:s['options'].update(speed=float('nan')),lambda s:s['events'][0].update(count=101),
            lambda s:s['events'][0].update(user='missing'),lambda s:s['users'].append(s['users'][0]),
            lambda s:s['options'].update(repeat=100),lambda s:s.update(version=True)]:
            data=scenario();edit(data)
            if data['options']['repeat']==100:data['events'][0]['count']=100;data['events'][1]['count']=100;data['events'].append(copy.deepcopy(data['events'][1]))
            with self.assertRaises(ValueError):validate(data)
    def test_simulated_reply_uses_simulation_read_setting(self):
        import main
        data=scenario();data['options']['read_comment']=False
        self.sim.start(data,background=False);self.sim.tick()
        simulation_memory=Mock()
        with patch('main.speak') as speak,patch('main.respond') as respond,patch('main.notify'):
            main.answer_live_comment(Mock(),Mock(),Mock(),self.live,threading.Event(),threading.Lock(),simulation_memory=simulation_memory)
            speak.assert_not_called();self.assertEqual(respond.call_args.kwargs['live_comment']['source'],'simulation')
            self.assertIs(respond.call_args.args[2],simulation_memory)
    def test_http_scenarios_simulation_and_auth_boundaries(self):
        from avatar_3d import AvatarServer
        ui=SimpleNamespace(live_comments=self.live,is_ready=False,emit=Mock())
        server=AvatarServer(ui,root=self.root);base=f'http://127.0.0.1:{server.http.server_port}'
        def request(path,data=None,token=True):
            headers={'Origin':base}
            if token:headers['X-Avatar-Token']=server.token
            body=json.dumps(data).encode() if data is not None else None
            with urlopen(Request(base+path,data=body,headers=headers),timeout=3) as result:return json.load(result)
        try:
            with self.assertRaises(HTTPError) as error:request('/api/scenarios',token=False)
            self.assertEqual(error.exception.code,403)
            self.assertEqual(len(request("/api/scenarios")),6)
            with self.assertRaises(HTTPError) as removed:request('/api/mic')
            self.assertEqual(removed.exception.code,404)
            saved=request('/api/simulator',dict(action='save',scenario=scenario()))['scenario']
            self.assertEqual(request('/api/scenarios?id='+saved['id'])['name'],'Thử tiếng Việt')
            request('/api/simulator',dict(action='inject',name='Test',comment='Chào',count=4))
            self.assertEqual(request('/api/live')['pending'],4)
            request('/api/simulator',dict(action='stop'))
            self.assertEqual(self.live.status,'disconnected')
        finally:server.close()




if __name__=='__main__':unittest.main()
