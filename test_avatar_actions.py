import tempfile
import threading
import unittest
from pathlib import Path
from unittest.mock import patch
from avatar_actions import ActionSettings,ActionParser,action_prompt
from conversation import Memory
import main

SAMPLE=Path('avatar_web/models/test.vrma')
class ActionTests(unittest.TestCase):
 def setUp(self):
  self.folder=tempfile.TemporaryDirectory(dir=Path.cwd());self.root=Path(self.folder.name)
  self.log_patch=patch('response_log.LOG_PATH',self.root/'responses.jsonl');self.log_patch.start()
  self.settings=ActionSettings(self.root/'actions')
  self.row=self.settings.put('Bắn tim',str(SAMPLE),'happy')
 def tearDown(self):self.log_patch.stop();self.folder.cleanup()
 def test_save_edit_disable_and_reload(self):
  loaded=ActionSettings(self.settings.root)
  self.assertEqual(loaded.snapshot()[0]['name'],'Bắn tim')
  self.assertTrue(loaded.file(self.row['id']).exists())
  with self.assertRaises(ValueError):loaded.put('bẮn   tim',str(SAMPLE))
  loaded.put('Bắn tim',enabled=False,action_id=self.row['id'])
  self.assertIsNone(loaded.file(self.row['id']))
  self.assertNotIn('Bắn tim',action_prompt(loaded.snapshot()))
  loaded.delete(self.row['id']);self.assertEqual(ActionSettings(loaded.root).snapshot(),[])
 def test_parser_every_split_and_unknown(self):
  source='(Happy, Bắn tim) Em yêu anh (không có clip).'
  for split in range(len(source)+1):
   parser=ActionParser(self.settings.snapshot())
   events=parser.feed(source[:split])+parser.feed(source[split:]);parser.finish()
   self.assertEqual(''.join(v for k,v in events if k=='text'),' Em yêu anh .')
   self.assertEqual(len([1 for k,v in events if k=='action']),1)
 def test_unclosed_nested_and_long_do_not_leak(self):
  parser=ActionParser(self.settings.snapshot())
  events=parser.feed('Xin chào (chưa đóng')
  self.assertTrue(parser.finish())
  self.assertEqual(events,[('text','Xin chào ')])
  parser=ActionParser(self.settings.snapshot())
  events=parser.feed('(Bắn (tim)) ok ('+'x'*10000+')')
  self.assertFalse(any(k=='action' for k,v in events))
  self.assertEqual(''.join(v for k,v in events if k=='text'),' ok ')
 def test_response_tts_never_receives_tags(self):
  class Client:
   def chat(self,**kwargs):
    self.context=kwargs['messages']
    for token in ['(','Hap','py, Bắn',' tim',') Em yêu anh. (không biết)']:
     yield {'message':{'content':token}}
  client=Client();spoken=[];events=[]
  memory=Memory(self.root/'memory.db')
  try:
   def fake_speak(voice,text,cancel,cue=None):
    spoken.append(text)
    if cue:main.notify('avatar_action',cue)
    return True
   with patch.object(main,'ACTION_SETTINGS',self.settings),patch.object(main,'notify',side_effect=lambda k,v:events.append((k,v))),patch.object(main,'speak',side_effect=fake_speak):
    main.respond(client,None,memory,'Chào em',threading.Event())
   self.assertEqual(' '.join(spoken).strip(),'Em yêu anh.')
   self.assertEqual(len([1 for k,v in events if k=='avatar_action']),1)
   self.assertIn('Bắn tim',client.context[0]['content'])
  finally:memory.db.close()
 def test_optional_emotion_action_and_neutral(self):
  for tag,emotion,action in [('(Happy, Neutral)','happy',None),('(Neutral, Bắn tim)','neutral',self.row['id']),('(Neutral, Neutral)','neutral',None),('(Sad, Không tồn tại)','sad',None)]:
   parser=ActionParser(self.settings.snapshot())
   events=parser.feed(tag+' Xin chào')
   command=next(v for k,v in events if k=='action')
   self.assertEqual(command['emotion'],emotion)
   self.assertEqual(command['id'],action)
   self.assertEqual(''.join(v for k,v in events if k=='text'),' Xin chào')
  self.assertIn('List biểu cảm:',action_prompt([]))
  self.assertIn('List hành động: Neutral.',action_prompt([]))
 def test_prompt_restricts_actions_to_enabled_names(self):
  self.settings.put('Ẩn động tác',str(SAMPLE),enabled=False)
  prompt=action_prompt(self.settings.snapshot())
  self.assertIn('List hành động: Neutral, Bắn tim.',prompt)
  self.assertNotIn('Ẩn động tác',prompt)
  self.assertIn('Không tự sáng tác hành động',prompt)
  self.assertIn('Không xuất thẻ chỉ có một phần',prompt)
  self.assertIn('bắt buộc dùng Neutral',prompt)
if __name__=='__main__':unittest.main()
