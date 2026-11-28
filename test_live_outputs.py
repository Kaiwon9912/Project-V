"""Protocol and bounded dispatch tests, without contacting real outputs."""
from contextlib import nullcontext
import json
import threading
import unittest
from unittest.mock import patch

from live_outputs import LiveOutputs, OBS, ProtocolError, VTubeStudio, _Dispatch


class Socket:
    def __init__(self, answer):
        self.sent = []
        self.answer = answer

    def send(self, message):
        self.sent.append(json.loads(message))

    def recv(self, *, timeout):
        return json.dumps(self.answer(self.sent))


class OutputsTests(unittest.TestCase):
    def test_obs_handshake_and_scene_allowlist(self):
        def answer(sent):
            if not sent:
                return {'op': 0, 'd': {'authentication': {'salt': 'salt', 'challenge': 'challenge'}}}
            if len(sent) == 1:
                return {'op': 2, 'd': {'negotiatedRpcVersion': 1}}
            return {'op': 7, 'd': {'requestId': sent[-1]['d']['requestId'],
                                  'requestType': 'SetCurrentProgramScene', 'requestStatus': {'result': True}}}

        sock = Socket(answer)
        obs = OBS(4455, 'password', ['Just Chatting'])
        with patch('live_outputs._connection', return_value=nullcontext(sock)) as connect:
            with self.assertRaises(ValueError):
                obs.scene('unapproved scene')
            connect.assert_not_called()
            obs.scene('Just Chatting')
        connect.assert_called_once_with(4455, 'obswebsocket.json')
        self.assertEqual(sock.sent[0]['op'], 1)
        self.assertEqual(sock.sent[0]['d']['rpcVersion'], 1)
        self.assertEqual(sock.sent[0]['d']['eventSubscriptions'], 0)
        self.assertEqual(sock.sent[0]['d']['authentication'], 'zTM5ki6L2vVvBQiTG9ckH1Lh64AbnCf6XZ226UmnkIA=')
        self.assertEqual(sock.sent[1]['d']['requestData'], {'sceneName': 'Just Chatting'})

    def test_obs_rejects_unauthenticated_server(self):
        sock = Socket(lambda sent: {'op': 0, 'd': {}})
        with patch('live_outputs._connection', return_value=nullcontext(sock)), self.assertRaises(ProtocolError):
            OBS(4455, 'password', ['Scene']).scene('Scene')
        self.assertEqual(sock.sent, [])

    def test_vts_auth_and_neutral_reset(self):
        def answer(sent):
            kind = sent[-1]['messageType']
            return {'requestID': sent[-1]['requestID'],
                    'messageType': kind.removesuffix('Request') + 'Response',
                    'data': {'authenticated': True} if kind == 'AuthenticationRequest' else {}}

        sock = Socket(answer)
        vts = VTubeStudio(8001, 'token', 'Miu LIVE', 'Miu LIVE', {'happy': 'smile.exp3.json'})
        with patch('live_outputs._connection', return_value=nullcontext(sock)) as connect:
            with self.assertRaises(ValueError):
                vts.expression('my-path.exp3.json')
            connect.assert_not_called()
            vts.expression('happy')
            vts.expression('neutral')
            vts.expression('neutral')
        self.assertEqual(connect.call_count, 2)
        self.assertEqual(sock.sent[0]['data']['authenticationToken'], 'token')
        self.assertEqual(sock.sent[1]['data'], {'expressionFile': 'smile.exp3.json', 'active': True, 'fadeTime': .2})
        self.assertEqual(sock.sent[3]['data'], {'expressionFile': 'smile.exp3.json', 'active': False})

    def test_no_eager_network_and_status_omits_credentials(self):
        env = {'OBS_WS_PASSWORD': 'secret-password', 'OBS_SCENES': '["Chat"]',
               'VTS_AUTH_TOKEN': 'secret-token', 'VTS_EXPRESSIONS': '{"happy": "smile.exp3.json"}'}
        with patch('live_outputs._connection') as connect:
            outputs = LiveOutputs.from_env(env)
            self.addCleanup(outputs.close)
            self.assertFalse(outputs.scene('other'))
            self.assertFalse(outputs.expression('arbitrary action'))
            connect.assert_not_called()
        snapshot = outputs.snapshot()
        self.assertEqual(snapshot['obs'], {'status': 'configured', 'scenes': ['Chat']})
        self.assertEqual(snapshot['vts'], {'status': 'configured'})
        self.assertNotIn('secret', str(snapshot))

    def test_dispatch_coalesces_to_most_recent_pending_value(self):
        started, release, done = (threading.Event() for _ in range(3))
        applied = []

        def apply(action):
            applied.append(action)
            if action == 'first':
                started.set()
                release.wait(timeout=2)
            else:
                done.set()

        dispatch = _Dispatch(apply)
        self.addCleanup(dispatch.close)
        dispatch.submit('first')
        self.assertTrue(started.wait(1))
        dispatch.submit('stale')
        dispatch.submit('latest')
        release.set()
        self.assertTrue(done.wait(1))
        self.assertEqual(applied, ['first', 'latest'])
