"""Offline rendered editor, scenario persistence, playback without audio input."""
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
from avatar_3d import AvatarServer
from tiktok_live import LiveComments


def run():
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        root=Path(folder);live=LiveComments(root/'live.json')
        ui=SimpleNamespace(live_comments=live,is_ready=True,emit=Mock())
        server=AvatarServer(ui)
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless=True)
                page=browser.new_page(viewport=dict(width=1600,height=1100),accept_downloads=True)
                errors=[];page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
                page.goto(f'http://127.0.0.1:{server.http.server_port}/simulator.html#{server.token}')
                page.wait_for_function("document.getElementById('scriptCount').textContent==='3'")
                page.wait_for_function("document.getElementById('name').value.length>0")
                page.locator('#new').click();page.locator('#name').fill('Kiểm thử nhóm bình luận')
                page.locator('#users .user-card').first.get_by_label('Tên hiển thị',exact=True).fill('Người xem thử')
                page.locator('[data-tab=timeline]').click()
                page.locator('#events .event-card').first.get_by_label('Mốc · giây / mm:ss',exact=True).fill('00:02')
                page.locator('#events .event-card').first.get_by_label('Số lượng',exact=True).fill('3')
                page.locator('#addEvent').click()
                page.locator('[data-tab=options]').click();page.locator('[data-opt=auto_reply]').uncheck()
                page.locator('#save').click();page.wait_for_function("document.getElementById('scriptCount').textContent==='4'")
                page.locator('#start').click();page.wait_for_function("document.getElementById('phase').textContent==='Đang chạy'")
                page.locator('#pause').click();page.wait_for_function("document.getElementById('phase').textContent==='Đã tạm dừng'")
                page.locator('#step').click();page.wait_for_selector('#preview li:nth-child(3)')
                assert len(live.comments)==3
                assert live.comments[0]['viewer']=='Người xem thử'
                page.locator('#resume').click();page.wait_for_function("document.getElementById('phase').textContent==='Đang chạy'")
                page.locator('#stop').click();page.wait_for_function("document.getElementById('phase').textContent==='Đã dừng'")
                page.locator('#manualCount').fill('2');page.locator('#inject').click()
                page.wait_for_function("document.getElementById('phase').textContent==='Gửi thử thủ công'")
                assert len(live.comments)==2
                page.locator('#stop').click();page.wait_for_function("document.getElementById('phase').textContent==='Đã dừng'")
                with page.expect_download() as download:
                    page.locator('#export').click()
                exported=root/'export.json';download.value.save_as(str(exported))
                data=json.loads(exported.read_text(encoding='utf-8'))
                assert data['version']==1 and data['events'][0]['count']==3
                page.locator('#importFile').set_input_files(str(exported))
                page.wait_for_function("document.getElementById('feedback').textContent.includes('Đã nhập JSON')")
                page.locator('#save').click();page.wait_for_function("document.getElementById('scriptCount').textContent==='5'")
                page.locator('#copy').click();page.wait_for_function("document.getElementById('scriptCount').textContent==='6'")
                page.locator('#delete').click();page.wait_for_function("document.getElementById('scriptCount').textContent==='5'")
                page.locator('[data-tab=timeline]').click()
                page.screenshot(path='docs/comment-simulator-preview.png',full_page=True)
                page.set_viewport_size(dict(width=390,height=844))
                assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
                page.screenshot(path='docs/comment-simulator-mobile.png',full_page=True)
                assert not errors,errors
                browser.close()
        finally:
            live.close()
            if live.simulator.thread:live.simulator.thread.join(2)
            server.close()
    print('Offline scenario editor, JSON import/export/copies, timeline controls and mobile layout: OK')


if __name__=='__main__':run()
