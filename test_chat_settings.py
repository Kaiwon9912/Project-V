import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
from chat_settings import ChatSettings, ModelResolver, system_prompt
class ChatSettingsTests(unittest.TestCase):
    def test_persistence_and_blank_fields(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            settings=ChatSettings(Path(folder)/'chat.json')
            settings.save(dict(settings.snapshot(),role='',style='',model='test:latest'))
            loaded=ChatSettings(settings.path).snapshot()
            self.assertEqual(loaded['model'],'test:latest')
            self.assertEqual(system_prompt('BASE',loaded),'BASE')
            loaded.update(role='Gia sư',style='Hỏi từng câu')
            self.assertIn('Gia sư',system_prompt('BASE',loaded))
            self.assertIn('Hỏi từng câu',system_prompt('BASE',loaded))
    def test_import_once_and_reuse_after_restart(self):
        with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
            root=Path(folder)
            file=root/'voice-model.gguf'
            file.write_bytes(b'GGUFtest')
            with patch('chat_settings.MODEL_DIR',root):
                settings=dict(role='',style='',source='local',local_path=str(file),model='')
                client=Mock()
                client.list.return_value=SimpleNamespace(models=[])
                client.create_blob.return_value='sha256:abc'
                def success():
                    yield {'status':'success'}
                client.create.return_value=success()
                resolver=ModelResolver()
                model=resolver.resolve(client,settings)
                self.assertEqual(resolver.resolve(client,settings),model)
                client.create_blob.assert_called_once()
                client.list.return_value=SimpleNamespace(models=[SimpleNamespace(model=model)])
                self.assertEqual(ModelResolver().resolve(client,settings),model)
                client.create.assert_called_once()
                with self.assertRaises(ValueError):
                    ChatSettings.validate(dict(settings,local_path=str(root.parent/'outside.gguf')))
    def test_model_choices_do_not_import_ollama_models(self):
        client=Mock()
        self.assertEqual(ModelResolver().resolve(client,dict(source='ollama',model='gemma4:e4b')),'gemma4:e4b')
        client.create.assert_not_called()
if __name__=='__main__': unittest.main()
