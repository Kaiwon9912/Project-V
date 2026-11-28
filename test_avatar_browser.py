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
        settings=ActionSettings(Path(folder)/'actions')
        action=settings.put('Bắn tim','avatar_web/models/test.vrma','happy')
        ui=SimpleNamespace(emit=Mock(),action_settings=settings)
        server=AvatarServer(ui)
        server.model=Path(folder)/'avatar.vrm'
        server.idles=ActionSettings(Path(folder)/'idles')
        server.rest=ActionSettings(Path(folder)/'rest')
        server.preference_path=Path(folder)/'preferences.json'
        server.view_path=Path(folder)/'view.json'
        server.view_settings=dict(focusMode=False,menuHidden=False,camera='full')
        server.appearance=Appearance(Path(folder)/'appearance.json')
        try:
            with sync_playwright() as p:
                browser=p.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless=True,args=['--enable-unsafe-webgpu','--use-angle=swiftshader','--enable-webgl'])
                page=browser.new_page(viewport={'width':1280,'height':850})
                errors=[]
                page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.http.server_port}/#{server.token}')
                page.wait_for_function('window.avatarDiagnostics && window.avatarDiagnostics().loaded',timeout=90000)
                page.wait_for_function('avatarDiagnostics().motion',timeout=30000)
                assert page.evaluate('avatarDiagnostics().rest')
                page.wait_for_timeout(600)
                assert page.evaluate('avatarDiagnostics().idle')=='rest'
                print('Initial:',page.evaluate('avatarDiagnostics()'))
                page.locator('#file').set_input_files('avatar_web/models/sample.vrm')
                page.wait_for_function("document.getElementById('modelName').textContent==='sample.vrm'")
                page.wait_for_timeout(1000)
                assert server.model.exists()
                server.publish(.12,'AI đang nói • kiểm thử')
                page.wait_for_function('avatarDiagnostics().mouth > .1')
                page.locator('#idleClip').set_input_files([{'name':'Idle A.vrma','mimeType':'application/octet-stream','buffer':Path('avatar_web/models/test.vrma').read_bytes()},{'name':'Idle B.vrma','mimeType':'application/octet-stream','buffer':Path('avatar_web/models/test.vrma').read_bytes()}])
                page.wait_for_function("document.getElementById('idleList').options.length===2")
                page.locator('#idleInterval').fill('1')
                page.locator('#saveAnimation').click()
                page.wait_for_timeout(300)
                assert server.preference_path.exists()
                server.publish(0,'Đang nghỉ')
                first_idle=page.evaluate('avatarDiagnostics().idle')
                page.wait_for_function("avatarDiagnostics().idle.startsWith('idle:')",timeout=5000)
                first_idle=page.evaluate('avatarDiagnostics().idle')
                page.wait_for_function('avatarDiagnostics().rest',timeout=8000)
                page.wait_for_timeout(700)
                assert page.evaluate('avatarDiagnostics().rest'), 'Must rest between one-shot idles'
                page.wait_for_function("avatarDiagnostics().idle.startsWith('idle:')",timeout=5000)
                assert page.evaluate('avatarDiagnostics().idle')!=first_idle
                page.locator('#restClip').set_input_files({'name':'Relax custom.vrma','mimeType':'application/octet-stream','buffer':Path('avatar_web/models/test.vrma').read_bytes()})
                page.wait_for_function("document.getElementById('restInfo').textContent.includes('Relax custom')")
                assert len(server.rest.snapshot())==1


                server.dispatch(action)
                page.wait_for_function('avatarDiagnostics().gesture',timeout=20000)
                assert 'Bắn tim' in page.locator('#actionStatus').inner_text()
                page.wait_for_function("avatarDiagnostics().emotion==='happy'")
                server.finish_speech()
                page.wait_for_function("avatarDiagnostics().emotion==='neutral' && !avatarDiagnostics().gesture && avatarDiagnostics().gestureQueue===0")
                server.dispatch(action)
                page.wait_for_function('avatarDiagnostics().gesture')
                server.cancel_actions()
                page.wait_for_function('!avatarDiagnostics().gesture && avatarDiagnostics().gestureQueue===0')
                server.dispatch(dict(id=None,name='Neutral',emotion='sad'))
                page.wait_for_function("avatarDiagnostics().emotion==='sad' && !avatarDiagnostics().gesture")
                server.dispatch(dict(id=None,name='Neutral',emotion='neutral'))
                page.wait_for_function("avatarDiagnostics().emotion==='neutral' && !avatarDiagnostics().gesture")
                assert page.request.post(f'http://127.0.0.1:{server.http.server_port}/api/stop').status==403
                page.locator('#stop').click()
                page.wait_for_timeout(200)
                ui.emit.assert_called_with('avatar_stop','')
                page.screenshot(path='docs/avatar-vrm-preview.png')
                page.locator('#actionSettings').click()
                page.wait_for_timeout(150)
                ui.emit.assert_called_with('open_action_settings','')
                page.reload()
                page.wait_for_function('window.avatarDiagnostics && window.avatarDiagnostics().loaded',timeout=30000)
                assert page.locator('#modelName').inner_text()=='Nhân vật đã lưu'
                assert page.locator('#idleInterval').input_value()=='1'
                assert page.locator('#idleList').locator('option').count()==2
                assert 'Relax custom' in page.locator('#restInfo').inner_text()
                page.locator('#clearRest').click()
                page.wait_for_function("document.getElementById('restInfo').textContent.includes('không dùng VRMA')")
                assert not server.rest.snapshot()
                page.reload()
                page.wait_for_function('window.avatarDiagnostics && window.avatarDiagnostics().loaded',timeout=30000)
                assert 'không dùng VRMA' in page.locator('#restInfo').inner_text()

                assert not errors,errors
                print('VRM persistence, audio, mapped VRMA action, cancellation, settings and stop passed')
                browser.close()
        finally:
            server.close()

if __name__ == "__main__":
    run()
