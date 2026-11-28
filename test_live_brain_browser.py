"""Opt-in rendered check of the d3 switch in the control room (Edge headless, no Ollama).

Run: .\\env\\Scripts\\python.exe test_live_brain_browser.py [screenshot.png]
"""
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
from avatar_3d import AvatarServer
from live_actions import ActionChooser, Brain
from test_live_brain import FakeClient, FakeDecider
from tiktok_live import LiveComments


def run(shot=None):
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        live = LiveComments(Path(folder) / 'live.json', upgraded=True)
        log = []
        client = FakeClient(loaded=['d3:latest'])
        live.brain = Brain(ActionChooser(lambda: None), client, factory=lambda model: FakeDecider(model, True, log),
                           attach=live.attach_screen)
        live.brain.sync(live.settings['decider'], live.settings['decider_model'], wait=True)
        ui = SimpleNamespace(live_comments=live, is_ready=True, emit=Mock())
        server = AvatarServer(ui)
        server.model = Path(folder) / 'absent.vrm'
        server.view_path = Path(folder) / 'view.json'
        server.view_settings = dict(focusMode=True, menuHidden=True, camera='full')
        try:
            with sync_playwright() as p:
                edge = Path('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
                browser = p.chromium.launch(executable_path=str(edge) if edge.exists() else None, headless=True)
                page = browser.new_page(viewport=dict(width=1440, height=1000))
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.http.server_port}/control.html#{server.token}')
                page.get_by_role('tab', name='AI và tính cách').click()
                status = page.locator('#brainStatus')
                page.wait_for_function("document.getElementById('brainStatus').textContent.includes('Đang chạy')")
                assert page.locator('[data-setting=decider]').is_checked()
                assert page.locator('[data-setting=decider_model]').input_value() == 'd3'
                page.locator('[data-setting=decider]').uncheck()
                page.wait_for_function("document.getElementById('brainStatus').textContent.includes('Đang tắt')")
                assert live.settings['decider'] is False and live.screen is None
                assert ('unload', 'd3') in log, log
                if shot:
                    page.locator('#brainStatus').locator('xpath=ancestor::div[contains(@class,"card")]').screenshot(path=shot)
                page.locator('[data-setting=decider]').check()
                page.wait_for_function("document.getElementById('brainStatus').textContent.includes('Đang chạy')")
                assert live.screen is not None
                client.installed = []
                page.locator('[data-setting=decider_model]').fill('d9')
                page.locator('[data-setting=decider_model]').press('Tab')
                page.wait_for_function("document.getElementById('brainStatus').textContent.includes('Chưa cài')")
                assert live.settings['decider_model'] == 'd9' and live.screen is None
                assert status.get_attribute('data-state') == 'missing'
                assert not errors, errors
                print('d3 switch: shown running, off unloads and detaches, on reattaches, missing model reported')
                browser.close()
        finally:
            server.close()
            live.close()


if __name__ == '__main__':
    run(sys.argv[1] if len(sys.argv) > 1 else None)
