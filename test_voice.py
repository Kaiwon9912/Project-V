import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from conversation import Memory, sentence_parts
from main import respond

class VoiceTests(unittest.TestCase):
    def test_persistence_and_forget(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            path = Path(folder)/'history.db'
            memory = Memory(path)
            memory.add('user', 'Tôi tên là An')
            memory.remember('Tên người dùng là An')
            memory.db.close()
            restored = Memory(path)
            self.assertEqual(restored.recent()[0]['content'], 'Tôi tên là An')
            self.assertIn('An', restored.recall('tên'))
            restored.forget()
            self.assertEqual(restored.recall('tên'), '')
            self.assertEqual(len(restored.recent()), 1)
            restored.db.close()
    def test_chunks(self):
        self.assertEqual(sentence_parts('Xin chào. Tôi đang'), (['Xin chào.'], 'Tôi đang'))

    def test_interrupted_text_is_not_stored_as_delivered(self):
        class Client:
            def chat(self, **kwargs):
                yield {'message':{'content':'Câu chưa nghe.'}}
                yield {'message':{'content':'Phần không được đọc.'}}
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            memory = Memory(Path(folder)/'test.db')
            cancel = threading.Event()
            def interrupt(*args):
                cancel.set()
                return False
            with patch('response_log.LOG_PATH',Path(folder)/'responses.jsonl'),patch('main.speak', side_effect=interrupt):
                respond(Client(), None, memory, 'Xin chào', cancel)
            answer = memory.recent()[-1]['content']
            self.assertIn('bị ngắt', answer)
            self.assertNotIn('Phần không được đọc', answer)
            self.assertNotIn('Câu chưa nghe', answer)
            memory.db.close()


if __name__ == '__main__':
    unittest.main()
