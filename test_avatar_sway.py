"""Talking sway settings of the avatar (saved by /api/animation-settings)."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock
import urllib.error
import urllib.request

from avatar_3d import AvatarServer, SWAY_DEFAULTS, sway_preferences
from avatar_actions import ActionSettings

BASE = dict(idle_interval=10, lip_delay=0, lip_gate=.003, lip_smoothing=25, gain=5, reactions=True)


class SwayPreferenceTests(unittest.TestCase):
    def test_defaults_and_kept_values(self):
        self.assertEqual(sway_preferences({}, {}), SWAY_DEFAULTS)
        current = dict(sway=False, sway_strength=1.5, sway_speed=.8, sway_idle=0.)
        self.assertEqual(sway_preferences({}, current), current)  # an old client keeps saved values
        self.assertEqual(sway_preferences(dict(sway_strength=0, sway_idle=1), current),
                         dict(current, sway_strength=0., sway_idle=1.))

    def test_rejects_bad_values(self):
        for value in (dict(sway='yes'), dict(sway_strength=2.5), dict(sway_speed=.2), dict(sway_idle=-1),
                      dict(sway_strength=float('nan')), dict(sway_speed=True), dict(sway_idle='abc')):
            with self.assertRaises(ValueError, msg=value):
                sway_preferences(value, {})


class SwayServerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        root = Path(folder.name)
        ui = SimpleNamespace(emit=Mock(), action_settings=ActionSettings(root / 'actions'))
        self.server = AvatarServer(ui)
        self.addCleanup(self.server.close)
        self.server.preference_path = root / 'preferences.json'
        self.server.preferences = dict(BASE, **SWAY_DEFAULTS)
        self.url = f'http://127.0.0.1:{self.server.http.server_port}/api/animation-settings'

    def post(self, body):
        request = urllib.request.Request(self.url, data=json.dumps(body).encode(), method='POST', headers={
            'Content-Type': 'application/json', 'X-Avatar-Token': self.server.token,
            'Origin': f'http://127.0.0.1:{self.server.http.server_port}'})
        try:
            with urllib.request.urlopen(request, timeout=5) as response:
                return response.status
        except urllib.error.HTTPError as error:
            return error.code

    def test_save_and_read_back(self):
        self.assertEqual(self.post(dict(BASE, sway=False, sway_strength=1.4, sway_speed=1.2, sway_idle=0)), 200)
        saved = json.loads(self.server.preference_path.read_text(encoding='utf-8'))
        self.assertEqual((saved['sway'], saved['sway_strength'], saved['sway_speed'], saved['sway_idle']),
                         (False, 1.4, 1.2, 0.))
        with urllib.request.urlopen(self.url, timeout=5) as response:
            preferences = json.loads(response.read())['preferences']
        self.assertFalse(preferences['sway'])
        self.assertEqual(preferences['sway_strength'], 1.4)

    def test_invalid_sway_is_refused_and_nothing_saved(self):
        self.assertEqual(self.post(dict(BASE, sway_strength=9)), 400)
        self.assertFalse(self.server.preference_path.exists())
        self.assertEqual(self.server.preferences['sway_strength'], 1.)

    def test_old_client_without_sway_fields_keeps_them(self):
        self.server.preferences['sway'] = False
        self.assertEqual(self.post(BASE), 200)
        self.assertFalse(self.server.preferences['sway'])


if __name__ == '__main__':
    unittest.main()
