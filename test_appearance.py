import tempfile
import unittest
from pathlib import Path
from appearance import Appearance,THEMES
from ui_theme import PALETTES
from desktop_ui import VoiceUI

def contrast(a,b):
 def lum(color):
  rgb=[int(color[i:i+2],16)/255 for i in (1,3,5)]
  rgb=[v/12.92 if v<=.04045 else ((v+.055)/1.055)**2.4 for v in rgb]
  return sum(v*w for v,w in zip(rgb,(.2126,.7152,.0722)))
 x,y=sorted((lum(a),lum(b)));return (y+.05)/(x+.05)

class AppearanceTests(unittest.TestCase):
 def test_save_and_reload_each_theme(self):
  with tempfile.TemporaryDirectory(dir=Path.cwd()) as folder:
   path=Path(folder)/'appearance.json'
   self.assertEqual(Appearance(path).theme,'light')
   for name in THEMES:
    Appearance(path).save(name);self.assertEqual(Appearance(path).theme,name)
   with self.assertRaises(ValueError):Appearance(path).save('invalid')
 def test_readable_palette_contrast(self):
  for name,p in PALETTES.items():
   for role in ('TEXT','MUTED','CYAN','PURPLE'):
    self.assertGreaterEqual(contrast(p[role],p['PANEL']),4.5,(name,role))
 def test_switch_live_without_discarding_session(self):
  ui=VoiceUI();ui.root.withdraw();ui.root.update()
  try:
   ui.process_event('user','Giữ nguyên hội thoại này')
   cancel,shutdown=ui.cancel,ui.shutdown
   for name,palette in PALETTES.items():
    ui.theme.apply(name);ui.root.update()
    self.assertEqual(ui.chat.cget('background'),palette['PANEL'])
    self.assertEqual(ui.chat.tag_cget('user','foreground'),palette['CYAN'])
    self.assertIn('Giữ nguyên hội thoại này',ui.chat.get('1.0','end'))
    self.assertIs(cancel,ui.cancel);self.assertIs(shutdown,ui.shutdown)
    self.assertFalse(shutdown.is_set())
   ui.process_event('startup',dict(stage='tts',progress=10,label='Đang nạp'))
   self.assertEqual(ui.loading_view.rows[0][0].cget('foreground'),PALETTES[ui.theme.name]['CYAN'])
  finally:ui.close()

if __name__=='__main__':unittest.main()
