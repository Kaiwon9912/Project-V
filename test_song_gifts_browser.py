"""Song gifts in Edge: settings page (upload, rename, save) and the strip above the model."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
from avatar_3d import AvatarServer
from avatar_actions import ActionSettings
from tiktok_live import LiveComments
from test_song_gifts import song_bytes

EDGE = 'C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe'


def run():
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        root = Path(folder)
        live = LiveComments(root / 'live.json', upgraded=True)
        actions = ActionSettings(root / 'actions')
        dance = actions.put('Happy dance', str(Path('avatar_web/models/test.vrma')), 'happy')
        song = root / 'Hat tang ban.mp3'
        song.write_bytes(song_bytes(root, 3.))
        ui = SimpleNamespace(live_comments=live, action_settings=actions, is_ready=True, emit=Mock())
        server = AvatarServer(ui)
        base = f'http://127.0.0.1:{server.http.server_port}'
        try:
            with sync_playwright() as p:
                browser = p.chromium.launch(executable_path=EDGE, headless=True)
                page = browser.new_page(viewport=dict(width=1440, height=1100))
                errors = []
                page.on('pageerror', lambda e: errors.append(str(e)))
                page.goto(f'{base}/gifts.html#{server.token}')
                page.wait_for_selector('#songSlots .song-slot')
                assert page.locator('#songSlots .song-slot').count() == 4
                first = page.locator('#songSlots .song-slot').first
                assert first.locator('button', has_text='Thử ô này').is_disabled()
                first.locator('input[type=file][accept*=mp3]').set_input_files(str(song))
                page.wait_for_function("document.querySelector('#songSlots .song-slot .song-slot-audio.ready')")
                assert 'Hat tang ban.mp3 · 0:03' in first.inner_text()
                first = page.locator('#songSlots .song-slot').first
                first.get_by_label('Tên bài hát (hiện dưới hình)').fill('Có chàng trai viết lên cây')
                first.get_by_label('Động tác dự phòng (khi chưa có VRMA riêng)').select_option(dance['id'])
                page.locator('#songSave').click()
                page.wait_for_function("document.getElementById('songDirty').textContent==='Đã lưu'")
                slot = live.songs.settings['slots'][0]
                assert slot['song'] == 'Có chàng trai viết lên cây' and slot['action_id'] == dance['id']
                assert live.songs.match(1, 'Rosa')
                page.locator('#songSlots').screenshot(path='docs/song-gifts-settings.png')
                page.set_viewport_size(dict(width=390, height=844))
                assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')

                live.status = 'connected'
                row = dict(_song=dict(live.songs.match(1, 'Rosa')), viewer='Lan', source='tiktok')
                live.songs.start(row, 3)
                stage = browser.new_page(viewport=dict(width=540, height=960))
                stage.on('pageerror', lambda e: errors.append(str(e)))
                stage.goto(f'{base}/stage.html#{server.token}')
                stage.wait_for_selector('.song-strip:not([hidden]) .song-card')
                assert stage.locator('.song-card').count() == 4
                names = stage.locator('.song-card figcaption').all_inner_texts()
                assert names[0] == 'Có chàng trai viết lên cây' and names[3] == 'Bài hát số 4', names
                stage.wait_for_selector('.song-card.playing')
                assert 'Lan' in stage.locator('.song-now').inner_text()
                stage.wait_for_function("[...document.querySelectorAll('.song-card img')].every(i=>i.complete&&i.naturalWidth>0)")
                box = stage.locator('.song-strip').bounding_box()
                assert box['x'] >= 0 and box['x'] + box['width'] <= 540, box
                stage.wait_for_timeout(1500)
                stage.screenshot(path='docs/song-gifts-stage.png')
                live.songs.stop()
                stage.wait_for_selector('.song-card.playing', state='detached')
                overlay = browser.new_page(viewport=dict(width=540, height=960))
                overlay.goto(f'{base}/live-overlay.html')
                overlay.wait_for_selector('.song-strip:not([hidden]) .song-card')
                assert not errors, errors
                browser.close()
        finally:
            live.close()
            server.close()
    print('Song gifts: upload, rename, save, stage strip with playing card, OBS overlay: OK')


if __name__ == '__main__':
    run()
