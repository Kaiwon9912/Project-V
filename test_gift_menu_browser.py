"""Avatar 3D gift menu in Edge: open, click a song gift (simulation), click during a real LIVE."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
from avatar_3d import AvatarServer, ROOT
from avatar_actions import ActionSettings
from tiktok_live import LiveComments
from test_song_gifts import song_bytes

EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'


def run(shot=None):
    view = ROOT / 'data/avatar-view.json'
    saved = view.read_bytes() if view.exists() else None  # the tab click below saves the view
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        root = Path(folder)
        live = LiveComments(root / 'live.json', upgraded=True)
        live.songs.put_file(0, 'audio', song_bytes(root))
        ui = SimpleNamespace(live_comments=live, action_settings=ActionSettings(root / 'actions'), is_ready=True, emit=Mock())
        server = AvatarServer(ui)
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=EDGE, headless=True)
                page = browser.new_page(viewport=dict(width=1280, height=860))
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(f'http://127.0.0.1:{server.http.server_port}/#{server.token}')
                page.wait_for_function('window.avatarDiagnostics?.().ready', timeout=60000)
                page.locator('#avatarTab').click()
                page.locator('.gift-menu-toggle').click()
                page.wait_for_selector('.gift-tile')
                tiles = page.locator('.gift-tile')
                assert tiles.count() >= 10, tiles.count()
                assert 'Đang hát' not in page.locator('.gift-menu-target').inner_text()
                assert 'giả lập' in page.locator('.gift-menu-target').inner_text()
                page.locator('.gift-menu-viewer').fill('Lan')
                tiles.first.click()
                page.wait_for_function("document.querySelector('.gift-menu-feedback').textContent.includes('Bài hát số 1')")
                row = live.gifts.rows[-1]
                assert (row['viewer'], row['source'], row['state'], live.source) == ('Lan', 'simulation', 'queued', 'simulation')
                if shot:
                    page.screenshot(path=shot)
                # During a real LIVE the click joins that session (still a labelled test gift).
                live.simulator.stop() if hasattr(live.simulator, 'stop') else None
                live.source, live.status = 'tiktok', 'connected'
                page.locator('.gift-menu-count [data-count="5"]').click()
                page.locator('.gift-tile', has_text='Rose').first.click()
                page.wait_for_function("document.querySelector('.gift-menu-target').textContent.includes('LIVE thật')")
                row = live.gifts.rows[-1]
                assert (row['gift']['name'], row['gift']['count'], row['verified'], live.source) == ('Rose', 5, False, 'tiktok')
                page.keyboard.press('Escape')
                assert page.locator('.gift-menu-panel').is_hidden()
                page.set_viewport_size(dict(width=390, height=844))
                page.locator('.gift-menu-toggle').click()
                assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
                box = page.locator('.gift-menu-panel').bounding_box()
                assert box['x'] >= 0 and box['x'] + box['width'] <= 390, box
                stage = browser.new_page(viewport=dict(width=540, height=960))
                stage.goto(f'http://127.0.0.1:{server.http.server_port}/stage.html#{server.token}')
                stage.wait_for_timeout(1500)
                assert stage.locator('.gift-menu').count() == 0  # never on the captured stage
                assert not errors, errors
                browser.close()
        finally:
            live.status = 'disconnected'
            live.close()
            server.close()
            if saved is not None:
                view.write_bytes(saved)
    print('Avatar 3D gift menu: open, song gift via simulation, test gift during LIVE, mobile, not on stage: OK')


if __name__ == '__main__':
    import sys
    run(sys.argv[1] if len(sys.argv) > 1 else None)
