"""M12: the track log keeps every line the AI said, with what it answered."""
import csv
import importlib.util
import io
from pathlib import Path
import tempfile
import threading
from types import SimpleNamespace
import unittest
from unittest.mock import patch
import xml.etree.ElementTree as ET
import zipfile

import main
import response_log
from track_log import TrackLog

spec = importlib.util.spec_from_file_location('track_log_tool', Path(__file__).parent / 'tools' / 'track_log.py')
tool = importlib.util.module_from_spec(spec)
spec.loader.exec_module(tool)
SHEET = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'


class TempDir(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory(dir=Path.cwd())
        self.addCleanup(folder.cleanup)
        self.folder = Path(folder.name)


class TrackLogTests(TempDir):
    def test_sentences_merge_and_filler_gets_its_own_row(self):
        log = TrackLog(self.folder / 'track.sqlite3', wall=lambda: 1000.0)
        self.addCleanup(log.close)
        log.line('Đợi Miu xíu nha.', mode='live', kind='filler', key='r1', input='An: hôm nay ăn gì', viewer='An')
        log.line('Miu ăn phở.', mode='live', kind='comment', key='r1', input='An: hôm nay ăn gì', viewer='An', ms=800)
        log.line('Còn bạn thì sao?', mode='live', kind='comment', key='r1', ms=700, done=False)
        log.line('Chào Bình nha!', mode='live', kind='join', key='r2', viewer='Bình')
        log.line('   ', kind='reply')  # nothing said: no row
        rows = log.query(oldest_first=True)
        self.assertEqual([(r['kind'], r['output']) for r in rows], [
            ('filler', 'Đợi Miu xíu nha.'), ('comment', 'Miu ăn phở. Còn bạn thì sao?'), ('join', 'Chào Bình nha!')])
        self.assertEqual(rows[0]['turn'], rows[1]['turn'])
        self.assertNotEqual(rows[1]['turn'], rows[2]['turn'])
        self.assertEqual((rows[1]['ms'], rows[1]['done'], rows[1]['input']), (1500, 0, 'An: hôm nay ăn gì'))
        self.assertEqual(log.line('x', kind='không có', mode='lạ'), rows[2]['id'] + 1)
        self.assertEqual(log.query(limit=1)[0]['kind'], 'system')
        self.assertEqual(log.query(limit=1)[0]['mode'], 'chat')

    def test_app_log_writes_only_after_start(self):
        import track_log
        path = self.folder / 'app.sqlite3'
        self.addCleanup(track_log.close)
        self.assertIsNone(track_log.record('Trước khi mở app.'))
        self.assertFalse(path.exists())
        track_log.start(path)
        self.assertEqual(track_log.record('Sau khi mở app.', kind='reply'), 1)
        track_log.close()
        self.assertIsNone(track_log.record('Sau khi tắt app.'))
        log = TrackLog(path)
        self.addCleanup(log.close)
        self.assertEqual([r['output'] for r in log.query()], ['Sau khi mở app.'])

    def test_turn_numbers_continue_after_reopening(self):
        path = self.folder / 'track.sqlite3'
        log = TrackLog(path)
        log.line('Một.', key='a')
        log.close()
        log = TrackLog(path)
        self.addCleanup(log.close)
        log.line('Hai.', key='a')  # same key in a new app run is a new turn
        self.assertEqual(sorted(r['turn'] for r in log.query()), [1, 2])

    def test_filters_and_like_escaping(self):
        log = TrackLog(':memory:')
        self.addCleanup(log.close)
        log.line('Giảm 50% hôm nay', mode='live', kind='comment', viewer='An_99', at_ms=1000, key=1)
        log.line('Giảm 50 nghìn', mode='live', kind='comment', viewer='An799', at_ms=2000, key=2)
        log.line('Chào cả nhà', mode='chat', kind='reply', input='hello Miu', at_ms=3000, key=3)
        self.assertEqual([r['output'] for r in log.query(text='50%')], ['Giảm 50% hôm nay'])
        self.assertEqual([r['viewer'] for r in log.query(viewer='an_')], ['An_99'])
        self.assertEqual([r['output'] for r in log.query(text='HELLO')], ['Chào cả nhà'])
        self.assertEqual(len(log.query(mode='live', kind=['comment', 'join'])), 2)
        self.assertEqual([r['at_ms'] for r in log.query(since_ms=1500, until_ms=3000)], [2000])
        self.assertEqual([r['at_ms'] for r in log.query(oldest_first=True, limit=2, offset=1)], [2000, 3000])
        stats = log.stats()
        self.assertEqual((stats['lines'], stats['first_ms'], stats['last_ms']), (3, 1000, 3000))
        self.assertEqual(stats['kinds'][0], dict(mode='live', kind='comment', lines=2))


class TrackContextTests(unittest.TestCase):
    def setUp(self):
        self.calls = []
        patcher = patch('main.track_log.record', lambda text, **fields: self.calls.append(dict(fields, text=text)))
        patcher.start()
        self.addCleanup(patcher.stop)
        self.addCleanup(lambda: setattr(response_log.LOCAL, 'trace', None))

    def line(self, cancel, kind=None, trace=None):
        response_log.LOCAL.trace = trace
        main.track_line('Lời AI.', cancel, kind, True, 900, 5000)
        return self.calls[-1]

    def test_private_chat_reply_and_proactive(self):
        reply = self.line(threading.Event(), trace=dict(kind='user', input='Miu ơi', id='t1'))
        self.assertEqual((reply['mode'], reply['kind'], reply['input'], reply['key']), ('chat', 'reply', 'Miu ơi', 't1'))
        proactive = self.line(threading.Event(), trace=dict(kind='proactive', input=main.PROACTIVE_PROMPT, id='t2'))
        self.assertEqual((proactive['kind'], proactive['input']), ('proactive', ''))

    def test_live_batch_join_filler_and_idle(self):
        row = dict(id='r1', kind='comment', viewer='An', comment='hi', source='tiktok',
                   _batch=[dict(viewer='An', comment='hôm nay ăn gì'), dict(viewer='Bình', comment='Miu xinh quá')])
        cancel = SimpleNamespace(track=main.live_track(row))
        trace = dict(kind='tiktok-live', event_type='comment', turn_kind='comment', input='x', id='t9')
        reply = self.line(cancel, trace=trace)
        self.assertEqual((reply['mode'], reply['kind'], reply['viewer'], reply['key'], reply['detail']),
                         ('live', 'comment', 'An, Bình', 'r1', ''))
        self.assertEqual(reply['input'], 'An: hôm nay ăn gì | Bình: Miu xinh quá')
        filler = self.line(cancel, kind='filler', trace=trace)
        self.assertEqual((filler['kind'], filler['key']), ('filler', 'r1'))
        join = self.line(SimpleNamespace(track=main.live_track(dict(id='r2', kind='join', viewer='Cúc', comment=''))))
        self.assertEqual((join['kind'], join['viewer'], join['input'], join['mode']), ('join', 'Cúc', '', 'live'))
        idle = self.line(SimpleNamespace(track=main.live_track(dict(id='r3', kind='idle', viewer='', comment='', source='simulation'))),
                         trace=dict(kind='simulation', turn_kind='story', id='t3'))
        self.assertEqual((idle['kind'], idle['detail'], idle['mode']), ('idle', 'story', 'simulation'))
        single = main.live_track(dict(id='r4', kind='comment', viewer='Dũng', comment='hello'))
        self.assertEqual((single['input'], single['viewer']), ('hello', 'Dũng'))
        gift = main.live_track(dict(id='r5', kind='gift', viewer='Én', comment='đã tặng Hoa hồng x5'))
        self.assertEqual((gift['kind'], gift['input'], gift['viewer']), ('gift', 'đã tặng Hoa hồng x5', 'Én'))

    def test_speak_logs_only_lines_that_were_heard(self):
        voice = SimpleNamespace(synthesize=lambda text: iter(()))

        def played(stream, cancel, ui, on_start=None, **kwargs):
            on_start()
            return True
        with patch('audio_playback.play_stream', played), patch('main.notify'):
            self.assertTrue(main.speak(voice, 'Chào **cả nhà**!', threading.Event()))
            main.speak(voice, 'Nghe thử giọng.', threading.Event(), track=False)
        with patch('audio_playback.play_stream', lambda *a, **k: False), patch('main.notify'):
            main.speak(voice, 'Không kịp nói.', threading.Event())
        self.assertEqual([c['text'] for c in self.calls], ['Chào cả nhà!'])
        self.assertEqual(self.calls[0]['done'], True)


class ToolTests(TempDir):
    def setUp(self):
        super().setUp()
        self.db = self.folder / 'track.sqlite3'
        log = TrackLog(self.db)
        log.line('Miu thích mèo <trắng> & "xinh".', mode='live', kind='comment', viewer='An', input='mèo gì?', key=1, ms=2500)
        log.line('Chào cả nhà!', mode='chat', kind='reply', input='hi', key=2)
        log.close()

    def test_xlsx_export_is_a_valid_workbook(self):
        out = self.folder / 'out.xlsx'
        with patch('sys.stdout', io.StringIO()):
            tool.main(['--db', str(self.db), 'export', '--mode', 'live', '-o', str(out)])
        with zipfile.ZipFile(out) as archive:
            self.assertIn('[Content_Types].xml', archive.namelist())
            sheet = ET.fromstring(archive.read('xl/worksheets/sheet1.xml'))
            ET.fromstring(archive.read('xl/workbook.xml'))
            ET.fromstring(archive.read('xl/styles.xml'))
        rows = [[''.join(t.text or '' for t in c.iter(SHEET + 't')) or (c.findtext(SHEET + 'v') or '')
                 for c in row] for row in sheet.iter(SHEET + 'row')]
        self.assertEqual(rows[0][:3], ['Thời gian', 'Chế độ', 'Loại'])
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][6], 'Miu thích mèo <trắng> & "xinh".')
        self.assertEqual(rows[1][8], '2.5')

    def test_csv_export_and_show(self):
        out = self.folder / 'out.csv'
        with patch('sys.stdout', io.StringIO()):
            tool.main(['--db', str(self.db), 'export', '--format', 'csv', '--search', 'cả nhà', '-o', str(out)])
        with open(out, encoding='utf-8-sig', newline='') as source:
            rows = list(csv.reader(source))
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[1][6], 'Chào cả nhà!')
        printed = io.StringIO()
        with patch('sys.stdout', printed):
            tool.main(['--db', str(self.db), 'show', '--kind', 'comment'])
            tool.main(['--db', str(self.db), 'stats'])
        self.assertIn('AI : Miu thích mèo', printed.getvalue())
        self.assertIn('2 dòng', printed.getvalue())
        with patch('sys.stderr', io.StringIO()), self.assertRaises(SystemExit):
            tool.main(['--db', str(self.db), 'show', '--day', '20-11-2026'])


if __name__ == '__main__':
    unittest.main()
