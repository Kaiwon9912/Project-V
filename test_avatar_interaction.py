import threading
import time
import unittest
from avatar_3d import AvatarServer,infer_phase,INTERACTION_PHASES

class AvatarInteractionTests(unittest.TestCase):
 def server(self):
  server=AvatarServer.__new__(AvatarServer)
  server.lock=threading.Lock();server.state={};server.phase='idle';server.phase_sequence=0;server.phase_at=time.time();server.phase_explicit=False
  return server
 def test_fallback_and_structured_phase_wins(self):
  server=self.server();server.publish(0,'Đang chuẩn bị phản hồi')
  self.assertEqual(server.phase,'thinking')
  server.set_phase('working');sequence=server.phase_sequence
  server.publish(.1,'Đang nói')
  self.assertEqual(server.phase,'working');self.assertEqual(server.phase_sequence,sequence)
  server.publish(.1,'Đang nói',phase='speaking')
  self.assertEqual(server.phase,'speaking')
 def test_repeat_transient_events_and_validation(self):
  server=self.server();server.set_phase('thinking');sequence=server.phase_sequence
  server.set_phase('thinking');self.assertEqual(server.phase_sequence,sequence)
  server.set_phase('success');sequence=server.phase_sequence
  server.set_phase('success');self.assertEqual(server.phase_sequence,sequence+1)
  with self.assertRaises(ValueError):server.set_phase('execute anything')
  with self.assertRaises(ValueError):server.publish(0,'',phase='unknown')
  self.assertEqual(server.phase,'success')
 def test_compatibility_inference(self):
  self.assertEqual(infer_phase(0,'AI đang suy nghĩ'),'thinking')
  self.assertEqual(infer_phase(0,'Có lỗi khi xử lý'),'error')
  self.assertEqual(infer_phase(0,'Nhắc lịch hôm nay'),'idle')
  self.assertEqual(infer_phase(0,'Đang thực hiện công việc'),'working')
  self.assertEqual(infer_phase(0,'Sẵn sàng'),'idle')
if __name__=='__main__':unittest.main()
