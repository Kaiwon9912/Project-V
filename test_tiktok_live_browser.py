"""Opt-in rendered control-room test using local synthetic comments, never TikTok."""
import asyncio
from pathlib import Path
import tempfile
from types import SimpleNamespace
from unittest.mock import Mock
from playwright.sync_api import sync_playwright
from avatar_3d import AvatarServer
from tiktok_live import LiveComments


def run():
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        class Client:
            def __init__(self, **kwargs):
                self.handlers = {}
                self.web = SimpleNamespace(close=self.close)
            def add_listener(self, event, callback):
                self.handlers[event.__name__] = callback
            async def start(self, **kwargs):
                return asyncio.create_task(self.run())
            async def run(self):
                await self.handlers['ConnectEvent'](None)
                await asyncio.Event().wait()
            async def disconnect(self):pass
            async def close(self):pass
        live = LiveComments(Path(folder)/'live.json', client_factory=Client, upgraded=True)
        ui = SimpleNamespace(live_comments=live, is_ready=True, emit=Mock())
        server = AvatarServer(ui)
        server.model = Path(folder)/'absent.vrm'
        server.view_path = Path(folder)/'view.json'
        server.view_settings = dict(focusMode=True, menuHidden=True, camera='full')
        try:
            with sync_playwright() as p:
                edge = Path('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
                browser = p.chromium.launch(executable_path=str(edge) if edge.exists() else None, headless=True)
                page = browser.new_page(viewport=dict(width=1440,height=1000))
                errors = []
                page.on('pageerror',lambda error:errors.append(str(error)))
                page.goto(f'http://127.0.0.1:{server.http.server_port}/control.html#{server.token}')
                page.wait_for_function("document.getElementById('statusText').textContent.includes('Chưa kết nối')")
                page.get_by_role('tab', name='Tương tác').click()
                page.locator('[data-setting=auto_reply]').uncheck()
                page.wait_for_function("document.getElementById('feedback').textContent.includes('Đã lưu')")
                assert live.settings['auto_reply'] is False
                page.get_by_role('tab', name='Kết nối').click()
                page.locator('#username').fill('@test_account')
                page.locator('#connectBtn').click()
                page.wait_for_function("document.getElementById('connectStatus').textContent.includes('Đang nhận')")
                page.get_by_role('tab', name='Trực tiếp').click()
                live.receive('one','An','Xin chào! Bạn có thể giới thiệu bản thân không?','1')
                live.receive('two','<img src=x onerror=alert(1)>','<script>alert(1)</script>','2')
                page.wait_for_selector('#comments li:nth-child(2)')
                assert page.locator('#comments img,#comments script').count()==0
                page.locator('#comments li', has_text='Xin chào').get_by_role('button', name='Trả lời').click()
                page.wait_for_function("document.getElementById('queueInfo').textContent.startsWith('1 chờ')")
                assert live.snapshot()['pending']==1
                row=live.take();live.finish(row,'replied','Chào An, mình là Miu nè!')
                page.wait_for_function("[...document.querySelectorAll('#memory li')].some(li=>li.textContent.includes('Chào An'))")
                page.screenshot(path='docs/control-room-preview.png')
                page.set_viewport_size(dict(width=390,height=844))
                assert page.locator('#pauseBtn').is_visible()
                page.get_by_role('tab', name='Kết nối').click()
                page.locator('#disconnectBtn').click()
                page.wait_for_function("document.getElementById('connectStatus').textContent.includes('Đã ngắt kết nối')")
                live.simulator.inject('Khách giả','Bình luận thử không cần TikTok',1)
                page.wait_for_function("document.getElementById('statusText').textContent.startsWith('Giả lập')")
                assert not errors,errors
                browser.close()
        finally:
            live.close()
            if live.thread:live.thread.join(5)
            server.close()
    print('Control room: settings, connection, comment selection, XSS text rendering, memory and layout: OK')


def run_memory(shots=None):
    """M8.5: the Memory tab against a real store in a temporary folder (never data/).
    ``shots``: a folder for screenshots (desktop and phone width); nothing is written in docs/."""
    import sys
    sys.path.insert(0, str(Path(__file__).parent))
    from long_memory import Embedder
    from test_long_memory import FakeEmbed
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        live = LiveComments(Path(folder)/'live.json', upgraded=True)
        embeds = FakeEmbed()
        live.embedder_factory = lambda model: Embedder(embeds, model=model)
        store = live.memory_store()
        dom = store.add('self', 'fact', 'Miu sợ đom đóm')
        tea = store.add('self', 'preference', 'Miu thích trà sữa trân châu')
        store.add('room', 'joke', '<img src=x onerror=alert(1)> Phòng gọi Miu là mèo hét', source_session='live-1763476200000')
        store.add('episode', 'summary', '18/11, 33 phút: bàn về game kinh dị', source_session='live-1763476200000')
        live.director.delivered(dict(id='i1', kind='idle', _brief={}), 'replied', 'Mọi người thích ăn món gì nhất vậy?')
        ui = SimpleNamespace(live_comments=live, is_ready=True, emit=Mock())
        server = AvatarServer(ui)
        server.model = Path(folder)/'absent.vrm'
        try:
            with sync_playwright() as p:
                edge = Path('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
                browser = p.chromium.launch(executable_path=str(edge) if edge.exists() else None, headless=True)
                page = browser.new_page(viewport=dict(width=1440, height=1000))
                errors, answers = [], []
                page.on('pageerror', lambda error: errors.append(str(error)))
                # confirm() is accepted; prompt() gets the next queued answer.
                page.on('dialog', lambda d: d.accept(answers.pop(0)) if d.type == 'prompt' else d.accept())
                base = f'http://127.0.0.1:{server.http.server_port}'
                page.goto(f'{base}/control.html#{server.token}')
                page.wait_for_function("document.getElementById('statusText').textContent.includes('Chưa kết nối')")
                page.get_by_role('tab', name='Bộ nhớ').click()
                items = '#longList .long-item'
                page.wait_for_function(f"document.querySelectorAll('{items}').length === 4")
                assert page.locator('#longList img').count() == 0, 'item text must render as text'
                assert 'Mọi người thích ăn món gì nhất vậy?' in page.locator('#askedList').inner_text()
                assert 'bge-m3' in page.locator('#memoryStatus').inner_text()
                # Search, without accents and with đ typed as d.
                page.locator('#longSearch').fill('dom dom')
                page.wait_for_function(f"document.querySelectorAll('{items}').length === 1")
                assert 'đom đóm' in page.locator(items).inner_text()
                page.locator('#longSearch').fill('')
                page.wait_for_function(f"document.querySelectorAll('{items}').length === 4")
                if shots:
                    page.screenshot(path=str(Path(shots)/'memory-tab.png'), full_page=True)
                # Delete one item.
                page.locator(items, has_text='đom đóm').get_by_role('button', name='Xóa').click()
                page.wait_for_function(f"document.querySelectorAll('{items}').length === 3")
                assert dom not in store.items
                # Edit one item: the text changes and its vector is computed again.
                row = page.locator(f'{items}[data-id="{tea}"]')
                row.get_by_role('button', name='Sửa').click()
                row.get_by_label('Nội dung mục').fill('Miu mê trà sữa khoai môn')
                row.get_by_role('button', name='Lưu').click()
                page.wait_for_function("document.getElementById('longList').textContent.includes('khoai môn')")
                assert store.items[tea]['text'] == 'Miu mê trà sữa khoai môn'
                live.embedder.background(lambda: None).result(5)
                assert store.items[tea]['vector'] is not None and store.items[tea]['embed_model'] == 'bge-m3'
                # Add an item by hand: pinned.
                page.locator('#addScope').select_option('room')
                page.locator('#addText').fill('Phòng hẹn tối thứ bảy chơi 2048')
                page.locator('#longAdd').get_by_role('button', name='Thêm').click()
                page.wait_for_function(f"document.querySelectorAll('{items}').length === 4")
                assert 'ghim' in page.locator(items, has_text='thứ bảy').inner_text()
                # Delete a scope.
                page.locator('#clearScope').select_option('episode')
                page.locator('#clearScopeBtn').click()
                page.wait_for_function(f"document.querySelectorAll('{items}').length === 3")
                assert not [i for i in store.items.values() if i['scope'] == 'episode']
                # Delete everything: a wrong confirmation is refused, then two steps succeed.
                answers.append('xoa')
                page.locator('#clearLong').click()
                page.wait_for_function("document.getElementById('feedback').textContent.includes('Gõ XÓA')")
                assert len(store.items) == 3
                answers.append('XÓA')
                page.locator('#clearLong').click()
                page.wait_for_function("document.getElementById('longList').textContent.includes('đang trống')")
                assert store.items == {}
                # Settings: change the embedding model; it applies at once.
                page.locator('[data-setting=embed_model]').fill('nomic-embed-text')
                page.locator('[data-setting=embed_model]').dispatch_event('change')
                page.wait_for_function("document.getElementById('feedback').textContent.includes('Đã lưu')")
                assert live.settings['embed_model'] == 'nomic-embed-text'
                page.locator('[data-setting=question_cooldown_min]').fill('45')
                page.locator('[data-setting=question_cooldown_min]').dispatch_event('change')
                page.wait_for_function("document.getElementById('feedback').textContent.includes('Đã lưu')")
                assert live.director.guard.settings['question_cooldown_min'] == 45
                # Short term: let the AI ask a question again.
                page.locator('#askedList').get_by_role('button', name='Cho hỏi lại').click()
                page.wait_for_function("document.getElementById('askedList').textContent.includes('Chưa có câu hỏi')")
                # Without the token the API refuses.
                codes = page.evaluate("""async () => [
                    (await fetch('/api/live/memory')).status,
                    (await fetch('/api/live/memory/export')).status,
                    (await fetch('/api/live', {method: 'POST', headers: {'Content-Type': 'application/json'},
                        body: JSON.stringify({action: 'memory_clear', scope: 'all', confirm: 'XÓA'})})).status]""")
                assert codes == [403, 403, 403], codes
                # Phone width: no sideways scrolling.
                store.add('self', 'fact', 'Miu ' + 'rất ' * 40 + 'thích mưa')
                page.locator('#memoryRefresh').click()
                page.set_viewport_size(dict(width=390, height=844))
                page.wait_for_function(f"document.querySelectorAll('{items}').length === 1")
                assert page.evaluate('document.documentElement.scrollWidth <= innerWidth'), 'horizontal scroll at 390 px'
                if shots:
                    page.screenshot(path=str(Path(shots)/'memory-tab-phone.png'), full_page=True)
                assert not errors, errors
                browser.close()
        finally:
            live.close()
            server.close()
    print('Memory tab: search, delete, edit with new vector, add, delete scope, delete all (two steps), '
          'embedding model, guard settings, token, phone width: OK')


if __name__=='__main__':
    import sys
    if sys.argv[1:2]==['memory']:run_memory(sys.argv[2] if len(sys.argv)>2 else None)
    else:run()
