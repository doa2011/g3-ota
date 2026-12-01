import hashlib, struct, sys, unittest
from pathlib import Path
from cryptography.hazmat.primitives.asymmetric import ec
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from g3_signing import sign,verify,raw_public,candidate_version,PUBLIC_HEX,public_key
class SigningTests(unittest.TestCase):
    def setUp(self):
        self.key=ec.generate_private_key(ec.SECP256R1())
        self.pub=raw_public(self.key.public_key())
        self.sha="abcdef"+"a"*34
        self.image=bytearray(512);self.image[0]=0xe9
        struct.pack_into("<I",self.image,32,0xabcd5432)
        self.image[288:320]=b"BRY88BBA15G".ljust(32,b"\0")
        self.image[320:352]=b"PHICOMM-DAIKIN-1:full".ljust(32,b"\0")
        self.image=bytes(self.image)
    def test_candidate_roundtrip(self):
        ver=candidate_version("1.0.0-abcdef",self.sha,123)
        self.assertEqual(ver,"1.0.0-rc.123")
        blob=sign(self.image,ver,self.sha,self.key,self.pub)
        self.assertEqual(verify(blob,self.pub,self.sha,self.image)["key_id"],2)
        self.assertEqual(verify(blob,self.pub)["payload_sha256"],hashlib.sha256(self.image).hexdigest())
        for offset in (12,16,20,116,128,191,192,511):
            tampered=bytearray(blob);tampered[offset]^=1
            with self.assertRaises(ValueError):verify(bytes(tampered),self.pub)
        with self.assertRaises(ValueError):verify(blob,PUBLIC_HEX)
        with self.assertRaises(ValueError):verify(blob,self.pub,"b"*40)
        with self.assertRaises(ValueError):sign(self.image,ver,self.sha,self.key)
    def test_wrong_hardware_and_identity(self):
        with self.assertRaises(ValueError):sign(bytes(512),"1.0.0-rc.1",self.sha,self.key,self.pub)
        with self.assertRaises(ValueError):candidate_version("1.0.0-123456",self.sha,1)
        self.assertEqual(raw_public(public_key()),PUBLIC_HEX)
