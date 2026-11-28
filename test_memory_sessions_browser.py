"""Opt-in rendered check of the Memory tab's sessions, private chat card and reset (Edge headless).

Everything runs on temporary copies: no real memory, history or log is read or changed.
Run: .\\env\\Scripts\\python.exe test_memory_sessions_browser.py [screenshot-folder]
"""
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import tempfile
import threading
import time
from types import SimpleNamespace
from unittest.mock import Mock, patch
from playwright.sync_api import sync_playwright
from avatar_3d import AvatarServer
from conversation import Memory
from live_memory import MemoryJournal
from tiktok_live import LiveComments

MIN = 60_000


def iso(ms):
    return datetime.fromtimestamp(ms / 1000, timezone.utc).isoformat()


def seed(folder, live):
    now = int(time.time() * 1000)
    live._open_store()
    store = live.store
    old, new = store.start_session('7709929089583942418'), store.start_session('7710000000000000001')
    with store._db:
        store._db.execute('UPDATE sessions SET started_at_ms=?, ended_at_ms=? WHERE session_id=?', (now - 26 * 60 * MIN, now - 25 * 60 * MIN, old))
        store._db.execute('UPDATE sessions SET started_at_ms=?, ended_at_ms=? WHERE session_id=?', (now - 40 * MIN, now - 5 * MIN, new))
    for index in range(3):
        store.record(store.event(new, 'comment', message_id=f'c{index}', text='hi'))
    store.record(store.event(new, 'join', message_id='j1'))
    store.record(store.event(old, 'comment', message_id='o1', text='hi'))
    store.set_memory_session(new, f'live-{now - 40 * MIN + 30}')
    long = live.memory_store()
    long.add('episode', 'summary', 'Buổi hôm qua: kể chuyện ma, cả phòng đoán tên con mèo.', source_session=f'live-{now - 26 * 60 * MIN + 80}')
    long.add('self', 'fact', 'Miu thích mèo trắng.', source_session=f'live-{now - 40 * MIN + 30}')
    long.add('room', 'fact', 'Phòng hay hỏi về game.', pinned=True)
    live.memory_journal = MemoryJournal(Path(folder) / 'live-memory.sqlite3')
    with live.memory_journal.db:
        for at, text in ((now - 30 * MIN, 'Mèo trắng là đẹp nhất luôn á.'), (now - 20 * MIN, 'Mọi người ăn tối chưa nè?')):
            live.memory_journal.db.execute("INSERT INTO spoken_ledger(channel, at_ms, kind, text, meta_json) VALUES('kenh', ?, 'comment', ?, '{}')", (at, text))
        live.memory_journal.db.execute("INSERT INTO session_notes VALUES('kenh', 0, ?, 'said', 'Đã bàn chuyện mèo trắng.', 1)", (now - 25 * MIN,))
    log = Path(folder) / 'responses.jsonl'
    rows = [dict(kind='tiktok-live', event_type='comment', started_at=iso(now - 30 * MIN), input='Miu thích mèo gì', output_spoken='Mèo trắng là đẹp nhất luôn á.'),
            dict(kind='tiktok-live', event_type='idle', started_at=iso(now - 20 * MIN), input='', output_spoken='Mọi người ăn tối chưa nè?')]
    log.write_text(''.join(json.dumps(r, ensure_ascii=False) + '\n' for r in rows), encoding='utf-8')
    chat = Memory(Path(folder) / 'conversation.sqlite3')
    chat.add('user', 'xin chào')
    chat.remember('Bạn uống cà phê sữa đá mỗi sáng.')
    chat.remember('Bạn đang học tiếng Nhật.')
    chat.db.close()
    return log, new


def run(shots=None):
    shots = Path(shots) if shots else None
    with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
        live = LiveComments(Path(folder) / 'live.json', upgraded=True)
        log, new = seed(folder, live)
        ui = SimpleNamespace(live_comments=live, is_ready=True, emit=Mock(), history_gate=threading.Lock())
        server = AvatarServer(ui)
        server.model = Path(folder) / 'absent.vrm'
        server.view_path = Path(folder) / 'view.json'
        server.chat_path = Path(folder) / 'conversation.sqlite3'
        server.view_settings = dict(focusMode=True, menuHidden=True, camera='full')
        try:
            with patch('response_log.LOG_PATH', log), sync_playwright() as p:
                edge = Path('C:/Program Files (x86)/Microsoft/Edge/Application/msedge.exe')
                browser = p.chromium.launch(executable_path=str(edge) if edge.exists() else None, headless=True)
                page = browser.new_page(viewport=dict(width=1280, height=1000))
                errors = []
                page.on('pageerror', lambda error: errors.append(str(error)))
                page.on('dialog', lambda dialog: dialog.accept('XÓA') if dialog.type == 'prompt' else dialog.accept())
                page.goto(f'http://127.0.0.1:{server.http.server_port}/control.html#{server.token}')
                page.get_by_role('tab', name='Bộ nhớ').click()
                sessions = page.locator('#sessionList > li')
                sessions.nth(1).wait_for()
                assert sessions.count() == 2
                first = sessions.nth(0)
                assert '3 bình luận' in first.inner_text() and '1 mục dài hạn' in first.inner_text(), first.inner_text()
                first.get_by_role('button', name='Xem').click()
                first.locator('.detail h4').first.wait_for()
                detail = first.locator('.detail').inner_text()
                for text in ('Miu thích mèo trắng.', 'Mèo trắng là đẹp nhất luôn á.', 'Đã bàn chuyện mèo trắng.', 'Miu thích mèo gì'):
                    assert text in detail, (text, detail)
                page.locator('#chatMemList > li').nth(1).wait_for()
                assert 'tin nhắn trong lịch sử' in page.locator('#chatInfo').inner_text()
                if shots:
                    page.locator('#sessionList').locator('xpath=ancestor::div[contains(@class,"card")]').screenshot(path=str(shots / 'sessions.png'))
                    page.locator('#chatMemList').locator('xpath=ancestor::div[contains(@class,"card")]').screenshot(path=str(shots / 'chat.png'))
                first.get_by_role('button', name='Xóa phiên').click()
                page.wait_for_function("document.querySelectorAll('#sessionList > li').length === 1")
                assert 'Đã xóa phiên' in page.locator('#feedback').inner_text()
                assert sorted(i['text'] for i in live.memory_store().items.values()) == [
                    'Buổi hôm qua: kể chuyện ma, cả phòng đoán tên con mèo.', 'Phòng hay hỏi về game.']
                assert log.read_text(encoding='utf-8') == ''
                page.locator('#chatMemList > li').first.get_by_role('button', name='Xóa').click()
                page.wait_for_function("document.querySelectorAll('#chatMemList > li').length === 1")
                page.locator('#resetMemory').click()
                page.wait_for_function("document.getElementById('feedback').textContent.includes('Đã reset')")
                page.wait_for_function("document.getElementById('sessionsInfo').textContent.startsWith('Chưa có phiên')")
                page.wait_for_function("document.getElementById('chatInfo').textContent.startsWith('0 điều')")
                assert live.memory_store().items == {}
                if shots:
                    page.locator('#resetMemory').locator('xpath=ancestor::div[contains(@class,"card")]').screenshot(path=str(shots / 'reset.png'))
                assert not errors, errors
                print('Memory tab: 2 sessions listed with counts and details, one deleted, a chat memory deleted, reset emptied everything')
                browser.close()
        finally:
            server.close()
            live.close()


if __name__ == '__main__':
    run(sys.argv[1] if len(sys.argv) > 1 else None)
