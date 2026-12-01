import unittest,sys,struct,zlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from sense_pack import validate_pack
def fixture():
    raw=b"\0\0\xff";directory=bytearray();payload=bytearray();offset=16+20*120
    for i in range(1,121):
        directory.extend(struct.pack("<HHHHIII",i,1,1,0,offset,3,zlib.crc32(raw)));payload.extend(raw);offset+=3
    return struct.pack("<8sIHH",b"IOTSNS01",offset,120,0)+directory+payload
class SenseTests(unittest.TestCase):
    def test_complete(self):self.assertEqual(validate_pack(fixture())["entries"],120)
    def test_corrupt(self):
        b=bytearray(fixture());b[-1]^=1
        with self.assertRaises(ValueError):validate_pack(b)
    def test_directory(self):
        b=bytearray(fixture());struct.pack_into("<I",b,24,0)
        with self.assertRaises(ValueError):validate_pack(b)
