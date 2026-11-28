"""Opt-in browser smoke for structured interaction phases; no mic or live AI."""
import tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock
from avatar_3d import AvatarServer
from avatar_actions import ActionSettings
from playwright.sync_api import sync_playwright

def run():
 with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
  folder=Path(folder);ui=SimpleNamespace(emit=Mock(),action_settings=ActionSettings(folder/'actions'))
  server=AvatarServer(ui);server.model=folder/'avatar.vrm';server.idles=ActionSettings(folder/'idles');server.rest=ActionSettings(folder/'rest');server.preference_path=folder/'preferences.json';server.view_path=folder/'view.json';server.view_settings=dict(focusMode=False,menuHidden=False,camera='full')
  server.preferences=dict(idle_interval=10.,lip_delay=0.,lip_gate=.003,lip_smoothing=25.,gain=5.,reactions=True)
  try:
   with sync_playwright() as p:
    browser=p.chromium.launch(executable_path='C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe',headless=True,args=['--enable-unsafe-webgpu','--use-angle=swiftshader','--enable-webgl'])
    page=browser.new_page(viewport={'width':1280,'height':900});errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
    page.goto(f'http://127.0.0.1:{server.http.server_port}/#{server.token}')
    page.wait_for_function('window.avatarDiagnostics && avatarDiagnostics().ready',timeout=90000)
    server.set_phase('thinking')
    page.wait_for_function("avatarDiagnostics().phase==='thinking' && avatarDiagnostics().reactionAngles.roll>.02")
    server.publish(.1,'Đang nói',phase='speaking')
    page.wait_for_function("avatarDiagnostics().phase==='speaking' && avatarDiagnostics().mouth>.1")
    for phase in ('working','success','error','reminder','listening','idle'):
     server.set_phase(phase);page.wait_for_function('(phase)=>avatarDiagnostics().phase===phase',arg=phase)
    page.locator('canvas').dblclick(position={'x':350,'y':450})
    page.wait_for_function('avatarDiagnostics().friendly')
    page.locator('#reactions').uncheck();page.locator('#saveAnimation').click();page.wait_for_timeout(250)
    assert server.preferences['reactions'] is False
    server.set_phase('thinking')
    page.wait_for_function('Math.abs(avatarDiagnostics().reactionAngles.roll)<.003',timeout=3000)
    page.reload();page.wait_for_function('window.avatarDiagnostics && avatarDiagnostics().ready',timeout=30000)
    assert not page.locator('#reactions').is_checked()
    server.dispatch(dict(id=None,name='Neutral',emotion='happy'))
    page.wait_for_function("avatarDiagnostics().emotion==='happy'")
    server.finish_speech()
    page.wait_for_function("avatarDiagnostics().emotion==='neutral'")
    assert not errors,errors
    print('Structured phases, gentle cues, friendly double-click, lip sync preservation and saved opt-out passed')
    browser.close()
  finally:server.close()
if __name__=='__main__':run()
