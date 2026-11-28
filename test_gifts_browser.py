"""Gift rules UI, fake-gift distinction, action binding and mobile layout."""
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
from avatar_3d import AvatarServer
from avatar_actions import ActionSettings
from tiktok_live import LiveComments


def run():
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        root=Path(folder);live=LiveComments(root/'live.json');actions=ActionSettings(root/'actions')
        action=actions.put('Bắn tim',str(Path('avatar_web/models/test.vrma')),'happy')
        ui=SimpleNamespace(live_comments=live,action_settings=actions,is_ready=True,emit=Mock());server=AvatarServer(ui)
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless=True)
                page=browser.new_page(viewport=dict(width=1440,height=1050));errors=[]
                page.on('pageerror',lambda e:errors.append(str(e)));page.on('dialog',lambda d:d.accept())
                page.goto(f'http://127.0.0.1:{server.http.server_port}/gifts.html#{server.token}')
                page.wait_for_selector('#defaultRule .gift-rule')
                page.locator('#addRule').click();rule=page.locator('#rules .gift-rule').first
                rule.get_by_label('Gift ID',exact=True).fill('123')
                rule.get_by_label('Tên gợi nhớ',exact=True).fill('Hoa thử')
                rule.get_by_label('Lời cảm ơn mẫu',exact=True).fill('Cảm ơn {viewer} vì {count} {gift}!')
                rule.get_by_label('Hành động Avatar',exact=True).select_option(action['id'])
                rule.get_by_label('Biểu cảm',exact=True).select_option('surprised')
                page.locator('#save').click();page.wait_for_function("document.getElementById('dirty').textContent==='Đã lưu'")
                assert live.gifts.settings['rules'][0]['action_id']==action['id']
                page.locator('#testId').fill('123');page.locator('#testName').fill('Hoa thử');page.locator('#testCount').fill('5');page.locator('#testCombo').check()
                page.locator('#testGift').click();page.wait_for_selector('#giftHistory li')
                assert len(live.gifts.rows)==1 and live.gifts.total_count==5
                assert not live.gifts.rows[0]['verified']
                assert page.locator('#giftHistory .event-tag').first.inner_text()=='QUÀ GIẢ LẬP'
                assert live.gifts.rows[0]['_rule']['emotion']=='surprised'
                page.locator('#testComment').click();page.wait_for_function("document.getElementById('feedback').textContent.includes('BÌNH LUẬN')")
                assert len(live.gifts.rows)==1 and len(live.comments)==1 and live.comments[0]['gift_claim']
                page.locator('#openActions').click();page.wait_for_function("document.getElementById('feedback').textContent.includes('desktop')")
                ui.emit.assert_called_with('open_action_settings','')
                page.screenshot(path='docs/gift-settings-preview.png',full_page=True)
                page.set_viewport_size(dict(width=390,height=844))
                assert page.evaluate('document.documentElement.scrollWidth<=window.innerWidth')
                page.locator('#stopTest').click();page.wait_for_function("document.getElementById('feedback').textContent.includes('Đã dừng')")
                assert live.status=='disconnected' and not live.gifts.pending
                assert not errors,errors
                browser.close()
        finally:
            live.close();server.close()
    print('Gift settings, action binding, combo finalization, fake comments and mobile layout: OK')


if __name__=='__main__':run()
