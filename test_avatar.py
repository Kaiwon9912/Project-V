import json
import struct
import unittest
from pathlib import Path
from avatar_3d import validate_vrm

def glb(doc):
    data=json.dumps(doc).encode()
    data+=b' '*((-len(data))%4)
    return b'glTF'+struct.pack('<IIII',2,20+len(data),len(data),0x4e4f534a)+data

class AvatarTests(unittest.TestCase):
    def test_real_vrm1_sample(self):
        doc=validate_vrm(Path('avatar_web/models/sample.vrm').read_bytes())
        self.assertIn('VRMC_vrm',doc['extensions'])
    def test_vrm0_container_and_reject_external_uri(self):
        self.assertIn('VRM',validate_vrm(glb({'extensions':{'VRM':{}}}))['extensions'])
        with self.assertRaises(ValueError):
            validate_vrm(glb({'extensions':{'VRM':{}},'images':[{'uri':'https://outside/texture.png'}]}))
    def test_reject_broken_or_plain_gltf(self):
        for data in (b'not a model',glb({'asset':{'version':'2.0'}}),glb({'extensions':{'VRM':{}}})[:-2]):
            with self.assertRaises(ValueError):validate_vrm(data)
if __name__=='__main__':unittest.main()
