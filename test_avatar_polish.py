"""Opt-in rendered UI checks for the Avatar Studio shell; no speech models/mic."""
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
from avatar_3d import AvatarServer
from avatar_actions import ActionSettings
from appearance import Appearance

def run():
 with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
  root=Path(folder);ui=SimpleNamespace(emit=Mock(),action_settings=ActionSettings(root/'actions'))
  server=AvatarServer(ui);server.model=root/'avatar.vrm';server.idles=ActionSettings(root/'idles');server.rest=ActionSettings(root/'rest');server.preference_path=root/'prefs.json';server.view_path=root/'view.json';server.view_settings=dict(focusMode=False,menuHidden=False,camera='full');server.appearance=Appearance(root/'appearance.json')
  try:
   with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless=True,args=['--enable-unsafe-webgpu','--use-angle=swiftshader','--enable-webgl'])
    page=browser.new_page(viewport={'width':1440,'height':1000});errors=[];page.on('pageerror',lambda e:errors.append(str(e)))
    page.goto(f'http://127.0.0.1:{server.http.server_port}/#{server.token}')
    page.wait_for_function('window.avatarDiagnostics?.().ready')
    page.wait_for_function("getComputedStyle(document.getElementById('loadingOverlay')).opacity==='0'")
    page.locator('#themeSelect').select_option('warm')
    page.wait_for_function("document.documentElement.dataset.theme==='warm'")
    assert Appearance(server.appearance.path).theme=='warm'
    page.reload();page.wait_for_function('window.avatarDiagnostics?.().ready')
    assert page.locator('#themeSelect').input_value()=='warm'
    server.appearance.save('light')
    page.wait_for_function("document.documentElement.dataset.theme==='light'")
    page.wait_for_function("getComputedStyle(document.getElementById('loadingOverlay')).opacity==='0'")
    page.screenshot(path='docs/avatar-light-theme.png')

    page.locator('#cameraPortrait').click();assert page.evaluate('avatarDiagnostics().camera')=='portrait'
    page.keyboard.press('1');assert page.evaluate('avatarDiagnostics().camera')=='full'
    page.locator('#toggleMenu').click();assert page.evaluate('avatarDiagnostics().menuHidden')
    page.locator('#toggleMenu').click();assert not page.evaluate('avatarDiagnostics().menuHidden')
    page.locator('#idleInterval').focus();page.keyboard.press('h');assert not page.evaluate('avatarDiagnostics().focusMode')
    page.locator('#cameraFull').focus();page.keyboard.press('h')
    assert page.evaluate('avatarDiagnostics().focusMode')
    for selector in ('#studioHeader','#controlPanel','.stage-footer'):
     assert page.locator(selector).evaluate("element=>getComputedStyle(element).visibility==='hidden'")
    page.wait_for_function("getComputedStyle(document.getElementById('showUI')).opacity==='0'",timeout=7000)
    page.screenshot(path='docs/avatar-focus-preview.png')
    assert server.view_path.exists()
    import json
    assert json.loads(server.view_path.read_text())['focusMode'] is True
    page.evaluate('localStorage.clear()')
    page.reload();page.wait_for_function('window.avatarDiagnostics?.().ready')
    assert page.evaluate('avatarDiagnostics().focusMode'), 'Restore from disk, not only localStorage'

    page.keyboard.press('Escape');assert not page.evaluate('avatarDiagnostics().focusMode')
    with page.expect_download() as download:
     page.locator('#capture').click()
    path=root/'capture.png';download.value.save_as(path)
    assert path.stat().st_size>10000
    from PIL import Image,ImageStat
    image=Image.open(path);assert max(ImageStat.Stat(image.convert('RGB')).stddev)>5
    page.set_viewport_size({'width':390,'height':844})
    page.locator('#toggleMenu').click()
    page.keyboard.press('h');assert page.evaluate('avatarDiagnostics().focusMode')
    page.keyboard.press('Escape');assert not page.evaluate('avatarDiagnostics().focusMode')
    page.screenshot(path='docs/avatar-mobile-preview.png')
    assert not errors,errors
    print('Avatar focus/recovery, menu, typing shortcuts, cameras, nonblank screenshot and mobile checks passed')
    browser.close()
  finally:server.close()

if __name__=='__main__':run()
