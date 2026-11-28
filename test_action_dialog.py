import tempfile
from pathlib import Path
import unittest
from unittest.mock import patch
from desktop_ui import VoiceUI
from avatar_actions import ActionSettings

SAMPLE=Path(__file__).parent/'avatar_web/models/test.vrma'


class ActionDialogTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory(dir=Path.cwd())
        self.settings=ActionSettings(Path(self.folder.name)/'actions')
        self.first=self.settings.put('Vẫy tay',str(SAMPLE))
        self.second=self.settings.put('Bắn tim',str(SAMPLE),enabled=False)
        self.ui=VoiceUI();self.ui.root.withdraw();self.ui.action_settings=self.settings
        self.ui.open_actions();self.editor=self.ui.action_editor;self.ui.root.update()
    def tearDown(self):self.ui.close();self.folder.cleanup()
    def select(self,row):
        self.editor.table.selection_set(row['id']);self.ui.root.update()

    def test_selection_displays_saved_path_and_metadata_edit_reuses_file(self):
        self.select(self.first);e=self.editor
        self.assertEqual(Path(e.source.get()),self.settings.file(self.first['id']))
        original=self.first['file'];files=set(self.settings.root.glob('*.vrma'))
        e.name.set('Chào bạn');self.assertEqual(e.save_button.cget('text'),'Lưu thay đổi')
        self.assertTrue(e.save());self.ui.root.update()
        self.assertEqual(self.settings.snapshot()[-1]['file'],original)
        self.assertEqual(files,set(self.settings.root.glob('*.vrma')))
        self.assertEqual(Path(e.source.get()).name,original);self.assertFalse(e.dirty)
        self.select(self.second)
        self.assertFalse(e.enabled.get());self.assertTrue(Path(e.source.get()).is_file())
        self.assertIsNone(self.settings.file(self.second['id']))
        self.assertEqual(Path(e.source.get()),self.settings.file(self.second['id'],include_disabled=True))

    def test_pending_edits_cancel_discard_save_and_revert(self):
        self.select(self.first);e=self.editor;e.name.set('Chưa lưu')
        with patch('action_dialog.messagebox.askyesnocancel',return_value=None):self.select(self.second)
        self.assertEqual(e.current,self.first['id']);self.assertEqual(e.name.get(),'Chưa lưu')
        e.revert();self.assertEqual(e.name.get(),'Vẫy tay');self.assertFalse(e.dirty)
        e.name.set('Đã lưu')
        with patch('action_dialog.messagebox.askyesnocancel',return_value=True):self.select(self.second)
        self.assertEqual(e.current,self.second['id'])
        self.assertEqual(next(r for r in self.settings.snapshot() if r['id']==self.first['id'])['name'],'Đã lưu')
        e.name.set('Bỏ sửa')
        with patch('action_dialog.messagebox.askyesnocancel',return_value=False):e.new();self.ui.root.update()
        self.assertIsNone(e.current);self.assertEqual(e.name.get(),'');self.assertEqual(e.source.get(),'')
        self.assertEqual(e.save_button.cget('text'),'Thêm hành động')
        self.assertIn('disabled',e.delete_button.state())

    def test_replace_clip_and_add_are_distinct_and_delete_is_confirmed(self):
        self.select(self.first);e=self.editor;original=self.first['file']
        e.source.set(str(SAMPLE.resolve()));self.assertTrue(e.save());self.ui.root.update()
        updated=next(r for r in self.settings.snapshot() if r['id']==self.first['id'])
        self.assertNotEqual(updated['file'],original)
        e.new();self.ui.root.update();e.name.set('Cúi chào');e.source.set(str(SAMPLE.resolve()))
        self.assertTrue(e.save());self.ui.root.update()
        self.assertEqual(len(self.settings.snapshot()),3);self.assertNotEqual(e.current,self.first['id'])
        with patch('action_dialog.messagebox.askyesno',return_value=False):e.remove()
        self.assertEqual(len(self.settings.snapshot()),3)
        with patch('action_dialog.messagebox.askyesno',return_value=True):e.remove()
        self.ui.root.update();self.assertEqual(len(self.settings.snapshot()),2);self.assertIsNone(e.current)


if __name__=='__main__':unittest.main()
