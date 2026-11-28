"""Opt-in browser smoke for the talking sway (Edge headless, sample VRM, no live AI).

Speaking without an action sways; a VRMA action takes over (sway fades out) and the sway comes
back afterwards; the switch turns it off and is saved. Run: .\\env\\Scripts\\python.exe test_avatar_sway_browser.py
"""
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
from avatar_3d import AvatarServer, SWAY_DEFAULTS
from avatar_actions import ActionSettings


def run():
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        folder = Path(folder)
        settings = ActionSettings(folder / 'actions')
        action = settings.put('Vẫy tay', 'avatar_web/models/test.vrma', 'happy')
        ui = SimpleNamespace(emit=Mock(), action_settings=settings)
        server = AvatarServer(ui)
        server.model = folder / 'avatar.vrm'
        server.idles = ActionSettings(folder / 'idles')
        server.rest = ActionSettings(folder / 'rest')
        server.preference_path = folder / 'preferences.json'
        server.view_path = folder / 'view.json'
        server.view_settings = dict(focusMode=False, menuHidden=False, camera='full')
        server.preferences = dict(idle_interval=600., lip_delay=0., lip_gate=.003, lip_smoothing=25., gain=5.,
                                  reactions=True, **SWAY_DEFAULTS)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',
                                            headless=True, args=['--enable-unsafe-webgpu', '--use-angle=swiftshader', '--enable-webgl'])
                page = browser.new_page(viewport={'width': 1280, 'height': 900})
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.http.server_port}/#{server.token}')
                page.wait_for_function('window.avatarDiagnostics && avatarDiagnostics().ready', timeout=90000)
                page.wait_for_function('avatarDiagnostics().loaded', timeout=60000)
                # At rest: a light sway (30 %).
                page.wait_for_function('Math.abs(avatarDiagnostics().sway-.3)<.03', timeout=5000)
                # A neutral line (no action): full sway, the torso leans both ways.
                server.dispatch(dict(id=None, name='Phản hồi LIVE', emotion='neutral'))
                server.publish(.1, 'Đang nói', phase='speaking')
                page.wait_for_function('avatarDiagnostics().sway>.95', timeout=5000)
                rolls = []
                for _ in range(32):  # ~5 s: more than one full lean cycle (~2.4 s) even at a slow frame rate
                    rolls.append(page.evaluate('avatarDiagnostics().swayRoll'))
                    page.wait_for_timeout(150)
                assert max(rolls) > .015 and min(rolls) < -.015, rolls
                # A line with an action: the VRMA owns the body, the sway fades out ...
                server.dispatch(action)
                page.wait_for_function('avatarDiagnostics().gesture', timeout=20000)
                page.wait_for_function('avatarDiagnostics().sway<.05', timeout=3000)
                # ... and comes back once the action is done while speech goes on.
                server.cancel_actions()
                page.wait_for_function('!avatarDiagnostics().gesture && avatarDiagnostics().sway>.9', timeout=5000)
                # Strength scales it live (before saving).
                page.locator('#toggleMenu').click()
                page.locator('#swayStrength').fill('0.5')
                page.wait_for_function('Math.abs(avatarDiagnostics().sway-.5)<.03', timeout=5000)
                # The switch turns it off; saving keeps it off after a reload.
                page.locator('#sway').uncheck()
                page.wait_for_function('avatarDiagnostics().sway<.01 && !avatarDiagnostics().swayEnabled', timeout=5000)
                assert page.locator('#swayStrength').is_disabled()
                page.locator('#saveAnimation').click()
                page.wait_for_timeout(300)
                assert server.preferences['sway'] is False and server.preferences['sway_strength'] == .5, server.preferences
                page.reload()
                page.wait_for_function('window.avatarDiagnostics && avatarDiagnostics().ready', timeout=60000)
                page.wait_for_function('!avatarDiagnostics().swayEnabled', timeout=10000)
                assert not page.locator('#sway').is_checked()
                assert page.locator('#swayStrength').input_value() == '0.5'
                assert not errors, errors
                print('Sway: rest share, neutral-line sway, VRMA takeover and return, live strength, saved switch passed')
                browser.close()
        finally:
            server.close()


if __name__ == '__main__':
    run()
