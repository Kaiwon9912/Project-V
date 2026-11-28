import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import Mock
from main import voice_thinking
from conversation import Memory, search_query

class ContextTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory()
        self.path = Path(self.folder.name)/'memory.db'
        self.memory = Memory(self.path)
    def tearDown(self):
        self.memory.db.close()
        self.folder.cleanup()
    def filler(self, count=15):
        for i in range(count):
            self.memory.add('user', f'Hôm nay đọc sách số {i}')
            self.memory.add('assistant', 'Được, mình sẽ giúp bạn.')
    def test_old_fact_retrieved_and_unrelated_excluded(self):
        self.memory.add('user', 'Dự án Sao Mai dùng SQLite và Python, đặt tại Đà Nẵng.')
        self.memory.add('assistant', 'Mình đã hiểu dự án Sao Mai.')
        self.memory.add('user', 'Bánh chuối dùng bột mì.')
        self.filler()
        query = 'Du an Sao Mai dat o dau?'
        self.memory.add('user', query)
        context = self.memory.build_context('Trợ lý.', query)
        combined = '\n'.join(m['content'] for m in context)
        self.assertIn('SQLite', combined)
        self.assertNotIn('Bánh chuối', combined)
        self.assertEqual(context[-1], {'role':'user', 'content':query})
        self.assertEqual(sum(m['content']==query for m in context), 1)
    def test_budget_and_full_current_input(self):
        self.filler()
        for i in range(12):
            self.memory.remember(f'Sở thích {i}: '+ 'ngắn gọn '*100)
        query = 'Hãy nói tiếp.'
        self.memory.add('user', query)
        context = self.memory.build_context('Hướng dẫn.', query, 1800)
        self.assertLessEqual(sum(len(m['content']) for m in context), 1800)
        self.assertEqual(context[-1]['content'], query)
        huge = 'Xin chào '*2000
        context = self.memory.build_context('Hướng dẫn.', huge, 1800)
        self.assertEqual(context[-1]['content'], huge)
        self.assertTrue(self.memory.last_context_stats['over_budget'])
    def test_followup_keeps_previous_turn(self):
        self.memory.add('user', 'So sánh SQLite và PostgreSQL.')
        self.memory.add('assistant', 'SQLite phù hợp cho ứng dụng nhỏ.')
        self.memory.add('user', 'Cái đầu tiên thì sao?')
        context = self.memory.build_context('Trợ lý.', 'Cái đầu tiên thì sao?')
        self.assertEqual([m['role'] for m in context], ['system','user','assistant','user'])
        self.assertIn('SQLite', context[1]['content'])
    def test_remember_forget_and_restart_index(self):
        self.memory.remember('Đà Nẵng là quê của tôi.')
        self.assertIn('Đà Nẵng', self.memory.recall('Da Nang'))
        self.memory.forget()
        self.assertEqual(self.memory.recall('Da Nang'), '')
        self.memory.remember('Python')
        self.memory.db.close()
        self.memory = Memory(self.path)
        self.assertEqual(self.memory.db.execute('SELECT count(*) FROM memories_fts WHERE memories_fts MATCH ?', ('Python',)).fetchone()[0], 1)
        self.assertNotIn('OR', search_query('" OR ( ) --'))
    def test_existing_schema_migration(self):
        legacy = Path(self.folder.name)/'legacy.db'
        with sqlite3.connect(legacy) as db:
            db.executescript('CREATE TABLE history(id INTEGER PRIMARY KEY,role TEXT,content TEXT,created_at TEXT DEFAULT CURRENT_TIMESTAMP); CREATE TABLE memories(content TEXT UNIQUE);')
            db.execute('INSERT INTO history(role,content) VALUES (?,?)', ('user','Dự án Sao Mai'))
            db.execute('INSERT INTO memories VALUES (?)', ('Tôi thích Python',))
        migrated = Memory(legacy)
        try:
            self.assertEqual(migrated.recent()[0]['content'], 'Dự án Sao Mai')
            self.assertIn('Python', migrated.recall('Python'))
            self.assertTrue(Path(str(legacy)+'.before-fts.bak').exists())
            migrated.db.execute("INSERT INTO history_fts(history_fts) VALUES('integrity-check')")
        finally:
            migrated.db.close()

    def test_model_capability_and_metrics(self):
        client = Mock()
        client.show.return_value = {'capabilities':['thinking']}
        self.assertFalse(voice_thinking(client))
        client.show.return_value = {'capabilities':['completion']}
        self.assertIsNone(voice_thinking(client))
        self.memory.build_context('Trợ lý.', 'Xin chào')
        self.memory.record_metrics(125., {'prompt_eval_count':100, 'prompt_eval_duration':25000000}, False)
        row = self.memory.db.execute('SELECT first_token_ms,prompt_tokens,prompt_eval_ms FROM response_metrics').fetchone()
        self.assertEqual(row, (125.,100,25.))

if __name__ == '__main__':
    unittest.main()
