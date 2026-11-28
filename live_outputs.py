"""Optional localhost OBS scene and VTube Studio expression outputs."""
import argparse
import base64
from contextlib import contextmanager
import hashlib
import json
import logging
import os
from pathlib import Path
import socket
from threading import Condition, Thread
import time
from uuid import uuid4


VTS_TOKEN_FILE = Path(__file__).resolve().parent / 'data' / 'vts-token.dpapi'
EMOTIONS = frozenset(('neutral', 'happy', 'relaxed', 'shy', 'playful', 'worried',
                      'sad', 'angry', 'surprised'))
_WIRE_LOG = logging.Logger('live_output_wire')
_WIRE_LOG.disabled = True


class ProtocolError(RuntimeError):
    def __init__(self, message, code=None):
        super().__init__(message)
        self.code = code


def _port(env, key, default):
    value = int(env.get(key, default))
    if not 1 <= value <= 65535:
        raise ValueError('Invalid localhost port')
    return value


def _digest(text):
    return base64.b64encode(hashlib.sha256(text.encode('utf-8')).digest()).decode('ascii')


@contextmanager
def _connection(port, protocol=None):
    from websockets.sync.client import connect

    address = ('127.0.0.1', port)
    # Supplying an already-connected socket also rules out a system proxy.
    with socket.create_connection(address, timeout=2) as sock:
        with connect(f'ws://127.0.0.1:{port}', sock=sock, open_timeout=2, close_timeout=.2,
                     max_size=512 * 1024, logger=_WIRE_LOG, subprotocols=[protocol] if protocol else None) as ws:
            yield ws


def _recv(ws, timeout=2):
    return json.loads(ws.recv(timeout=timeout))


class OBS:
    def __init__(self, port, password, scenes):
        self.port = port
        self._password = password
        self.scenes = tuple(scenes)

    def scene(self, name):
        if name not in self.scenes:
            raise ValueError('Scene outside allowlist')
        with _connection(self.port, 'obswebsocket.json') as ws:
            hello = _recv(ws)
            if hello.get('op') != 0:
                raise ProtocolError('OBS hello missing')
            authentication = hello['d'].get('authentication')
            if not authentication or not self._password:
                raise ProtocolError('OBS authenticated server required')
            secret = _digest(self._password + authentication['salt'])
            identify = {'rpcVersion': 1, 'eventSubscriptions': 0,
                        'authentication': _digest(secret + authentication['challenge'])}
            ws.send(json.dumps({'op': 1, 'd': identify}))
            if _recv(ws).get('op') != 2:
                raise ProtocolError('OBS authentication rejected')
            request_id = uuid4().hex
            ws.send(json.dumps({'op': 6, 'd': {
                'requestType': 'SetCurrentProgramScene', 'requestId': request_id,
                'requestData': {'sceneName': name},
            }}))
            response = _recv(ws)
            data = response.get('d', {})
            if (response.get('op') != 7 or data.get('requestId') != request_id
                    or data.get('requestType') != 'SetCurrentProgramScene'
                    or data.get('requestStatus', {}).get('result') is not True):
                raise ProtocolError('OBS scene request failed')


class VTubeStudio:
    def __init__(self, port, token, plugin, developer, expressions):
        self.port = port
        self._token = token
        self._plugin = {'pluginName': plugin, 'pluginDeveloper': developer}
        self.expressions = dict(expressions)
        self._active = None

    def _request(self, ws, kind, data, timeout=2):
        request_id = uuid4().hex
        ws.send(json.dumps({
            'apiName': 'VTubeStudioPublicAPI', 'apiVersion': '1.0', 'requestID': request_id,
            'messageType': kind + 'Request', 'data': data,
        }))
        response = _recv(ws, timeout)
        if response.get('requestID') != request_id:
            raise ProtocolError('VTube Studio response ID mismatch')
        if response.get('messageType') == 'APIError':
            raise ProtocolError('VTube Studio request rejected', response.get('data', {}).get('errorID'))
        if response.get('messageType') != kind + 'Response':
            raise ProtocolError('VTube Studio request rejected')
        return response.get('data', {})

    def authorize(self):
        # Called only by the explicit authorization CLI.
        with _connection(self.port) as ws:
            token = self._request(ws, 'AuthenticationToken', self._plugin, timeout=90).get('authenticationToken')
            if not isinstance(token, str) or not token:
                raise ProtocolError('VTube Studio authorization rejected')
            return token

    def expression(self, emotion):
        if emotion != 'neutral' and emotion not in self.expressions:
            raise ValueError('Expression outside allowlist')
        target = self.expressions.get(emotion)
        if not target and not self._active:
            return False
        with _connection(self.port) as ws:
            auth = self._request(ws, 'Authentication', dict(self._plugin, authenticationToken=self._token))
            if auth.get('authenticated') is not True:
                raise ProtocolError('VTube Studio authentication rejected')
            if self._active and self._active != target:
                try:
                    self._request(ws, 'ExpressionActivation', {'expressionFile': self._active, 'active': False})
                except ProtocolError as error:
                    if error.code not in (651, 652):  # Missing expression or model after a model switch.
                        raise
                self._active = None
            if target:
                self._active = target
                self._request(ws, 'ExpressionActivation', {'expressionFile': target, 'active': True, 'fadeTime': .2})


class _Dispatch:
    """One in-flight command and at most one pending command per output."""

    def __init__(self, execute=None, status='disabled'):
        self.execute = execute
        self.status = 'configured' if execute else status
        self.condition = Condition()
        self.pending = None
        self.worker = None
        self.closed = False

    def submit(self, action):
        with self.condition:
            if self.closed or not self.execute:
                return False
            self.pending = (action, time.monotonic())
            self.condition.notify()
            if self.worker is None:
                self.worker = Thread(target=self._run, daemon=True, name='live-output')
                self.worker.start()
            return True

    def _run(self):
        while True:
            with self.condition:
                self.condition.wait_for(lambda: self.closed or self.pending is not None)
                if self.closed:
                    return
                action, queued_at = self.pending
                self.pending = None
            if time.monotonic() - queued_at > 3:
                continue
            try:
                if self.execute(action) is False:
                    continue
                status = 'ok'
            except Exception:
                # Protocol errors may carry sensitive fields. Report fixed state only.
                status = 'unavailable'
            with self.condition:
                self.status = status

    def close(self):
        with self.condition:
            self.closed = True
            self.pending = None
            self.condition.notify()


def _vts(env, expressions, token):
    plugin = env.get('VTS_PLUGIN_NAME', 'Miu LIVE')
    developer = env.get('VTS_PLUGIN_DEVELOPER', 'Miu LIVE')
    if any(not 3 <= len(value) <= 32 for value in (plugin, developer)):
        raise ValueError('Invalid VTube Studio plugin identity')
    return VTubeStudio(_port(env, 'VTS_WS_PORT', 8001), token, plugin, developer, expressions)


class LiveOutputs:
    def __init__(self, obs=None, vts=None, obs_status='disabled', vts_status='disabled'):
        self._scenes = obs.scenes if obs else ()
        self._expressions = frozenset(vts.expressions) if vts else frozenset()
        self._obs = _Dispatch(obs.scene if obs else None, obs_status)
        self._vts = _Dispatch(vts.expression if vts else None, vts_status)

    @classmethod
    def from_env(cls, env=None):
        env = os.environ if env is None else env
        obs, vts = None, None
        obs_status, vts_status = 'disabled', 'disabled'
        try:
            scenes = json.loads(env.get('OBS_SCENES', '[]'))
            if not isinstance(scenes, list) or any(not isinstance(name, str) or not name.strip() or len(name) > 100
                                                   for name in scenes) or len(scenes) > 30:
                raise ValueError('Invalid OBS scenes')
            if scenes and env.get('OBS_WS_PASSWORD'):
                obs = OBS(_port(env, 'OBS_WS_PORT', 4455), env['OBS_WS_PASSWORD'], scenes)
            elif scenes:
                obs_status = 'credentials_required'
        except (ValueError, TypeError):
            obs_status = 'invalid_config'
        try:
            expressions = json.loads(env.get('VTS_EXPRESSIONS', '{}'))
            if not isinstance(expressions, dict) or any(
                emotion not in EMOTIONS or not isinstance(name, str) or not name.endswith('.exp3.json')
                or '/' in name or '\\' in name or ':' in name or len(name) > 100
                for emotion, name in expressions.items()
            ):
                raise ValueError('Invalid VTS expression mapping')
            if expressions:
                token = env.get('VTS_AUTH_TOKEN', '')
                if not token and VTS_TOKEN_FILE.is_file():
                    from eleven_voice import open_key
                    token = open_key(VTS_TOKEN_FILE.read_text(encoding='utf-8').strip())
                if token:
                    vts = _vts(env, expressions, token)
                else:
                    vts_status = 'credentials_required'
        except (ValueError, TypeError, OSError):
            vts_status = 'invalid_config'
        return cls(obs, vts, obs_status, vts_status)

    def scene(self, name):
        return isinstance(name, str) and name in self._scenes and self._obs.submit(name)

    def expression(self, emotion):
        if not isinstance(emotion, str):
            return False
        # For unmapped emotion labels, clear the last mapped expression.
        if emotion in EMOTIONS:
            return self._vts.submit(emotion if emotion in self._expressions else 'neutral')
        return False

    def snapshot(self):
        return {'obs': {'status': self._obs.status, 'scenes': list(self._scenes)},
                'vts': {'status': self._vts.status}}

    def close(self):
        self._obs.close()
        self._vts.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--authorize-vts', action='store_true', required=True,
                        help='Request authorization in the local VTube Studio window and save the token.')
    parser.parse_args()
    from eleven_voice import seal_key
    print('Hãy bấm Allow trong cửa sổ VTube Studio để cấp quyền biểu cảm cho Miu.')
    try:
        token = _vts(os.environ, {}, '').authorize()
        VTS_TOKEN_FILE.parent.mkdir(parents=True, exist_ok=True)
        temporary = VTS_TOKEN_FILE.with_suffix('.tmp')
        temporary.write_text(seal_key(token), encoding='utf-8')
        temporary.replace(VTS_TOKEN_FILE)
    except Exception:
        parser.exit(1, 'Chưa cấp quyền được. Kiểm tra VTube Studio đã mở và bật Plugin API.\n')
    print('Đã lưu token VTube Studio mã hóa theo tài khoản Windows.')


if __name__ == '__main__':
    main()
