import tempfile
import unittest
from datetime import datetime,timezone,timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock,patch
import threading
from context_time import VN,date_window,utc_sql,ContextSettings,deletion_window
from conversation import Memory

class TimeTests(unittest.TestCase):
 def setUp(self):
  self.folder=tempfile.TemporaryDirectory(dir=Path.cwd());self.path=Path(self.folder.name)/'memory.db';self.memory=Memory(self.path)
  self.now=datetime(2026,11,1,10,0,tzinfo=VN)
 def tearDown(self):self.memory.db.close();self.folder.cleanup()
 def insert(self,date,text,role='user'):
  self.memory.db.execute('INSERT INTO history(role,content,created_at) VALUES (?,?,?)',(role,text,date));self.memory.db.commit()
 def test_relative_and_specific_dates(self):
  for query,expected in [('Hôm qua tôi đã hỏi gì','2026-10-30 17:00:00'),('Ngày 15 tháng trước tôi đã nói gì','2026-10-14 17:00:00'),('Ngày 01/10/2026 lúc 15 giờ tôi hỏi gì','2026-10-01 08:00:00')]:
   window=date_window(query,self.now);self.assertEqual(utc_sql(window[0]),expected)
  window=date_window('ngày 31 tháng trước',datetime(2026,1,5,tzinfo=VN));self.assertEqual(window[0].year,2025)
  with self.assertRaises(ValueError):date_window('ngày 31 tháng 2 năm 2026',self.now)
 def test_context_filters_local_day_and_no_keyword_needed(self):
  self.insert('2026-10-30 16:59:59','Ngoài khoảng trước')
  self.insert('2026-10-30 17:00:00','Đầu ngày hỏi Python')
  self.insert('2026-10-31 16:59:59','Cuối ngày hỏi SQLite')
  self.insert('2026-10-31 17:00:00','Ngoài khoảng sau')
  query='Ngày hôm qua tôi đã hỏi gì?';self.memory.add('user',query)
  context=self.memory.build_context('Trợ lý.',query,now=self.now)
  text=context[0]['content']
  self.assertIn('Đầu ngày hỏi Python',text);self.assertIn('Cuối ngày hỏi SQLite',text)
  self.assertNotIn('Ngoài khoảng',text)
  self.assertIn('2026-11-01 10:00:00',text)
  self.assertEqual(self.memory.last_context_stats['temporal_total'],2)
 def test_missing_partial_and_invalid_never_fabricated(self):
  result=self.memory.build_context('Trợ lý.','Hôm qua tôi đã hỏi gì?',now=self.now)
  self.assertIn('Không có lịch sử',result[0]['content'])
  self.insert('2026-10-31 02:00:00','Hỏi số một');self.insert('2026-10-31 03:00:00','Hỏi số hai')
  result=self.memory.build_context('Trợ lý.','Hôm qua tôi đã hỏi gì?',settings={'temporal_limit':1},now=self.now)
  self.assertIn('chỉ là một phần',result[0]['content'])
  self.assertIn('không hợp lệ',self.memory.build_context('Trợ lý.','Ngày 31 tháng 2 tôi đã hỏi gì?',now=self.now)[0]['content'])
 def test_deletion_ranges_and_fts(self):
  self.insert('2026-11-01 01:59:59','Old marker')
  self.insert('2026-11-01 02:00:00','Recent marker')
  self.insert('2026-11-01 03:00:00','New marker')
  settings=ContextSettings(Path(self.folder.name)/'settings.json').snapshot()
  start,end,_=deletion_window(settings,self.now)
  self.assertEqual((start,end),('2026-11-01 02:00:00','2026-11-01 03:00:00'))
  self.assertEqual(self.memory.delete_history(start,end),1)
  self.assertEqual(self.memory.db.execute("SELECT count(*) FROM history_fts WHERE history_fts MATCH 'Recent'").fetchone()[0],0)
  self.memory.remember('Keep me')
  self.memory.delete_history()
  self.assertEqual(self.memory.history_count(),0)
  self.assertIn('Keep me',self.memory.recall('Keep'))
  self.memory.db.execute("INSERT INTO history_fts(history_fts) VALUES('integrity-check')")
 def test_confirmation_cancel_and_accept(self):
  import context_dialog
  self.memory.add('user','Delete test')
  ui=SimpleNamespace(history_gate=threading.Lock(),events=__import__('queue').Queue(),stop=Mock(),chat=Mock(),emit=Mock())
  settings=ContextSettings(Path(self.folder.name)/'settings.json').snapshot();settings['delete_mode']='all'
  class LocalMemory(Memory):
   def __init__(inner,path):super().__init__(self.path)
  with patch.object(context_dialog,'Memory',LocalMemory),patch.object(context_dialog.messagebox,'askyesno',return_value=False) as confirm:
   self.assertIsNone(context_dialog.confirm_delete(ui,settings,None));self.assertEqual(self.memory.history_count(),1);confirm.assert_called_once()
  with patch.object(context_dialog,'Memory',LocalMemory),patch.object(context_dialog.messagebox,'askyesno',return_value=True):
   self.assertEqual(context_dialog.confirm_delete(ui,settings,None),1);self.assertEqual(self.memory.history_count(),0)
 def test_saved_settings(self):
  path=Path(self.folder.name)/'settings.json';settings=ContextSettings(path)
  settings.save(dict(settings.snapshot(),timezone='UTC',delete_unit='days',delete_amount=3,max_chars=8000))
  restored=ContextSettings(path).snapshot();self.assertEqual(restored['delete_amount'],3);self.assertEqual(restored['max_chars'],8000)

if __name__=='__main__':unittest.main()
