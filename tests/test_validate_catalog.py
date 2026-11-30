import hashlib
import json
import tempfile
import unittest
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from validate_catalog import validate_manifest

class CatalogValidationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.root = Path(self.temp.name)
        self.channel = self.root / "g3" / "dev"
        self.channel.mkdir(parents=True)
        self.asset = self.channel / "build-1" / "screen.bin"
        self.asset.parent.mkdir()
        self.asset.write_bytes(bytes(421888))
        self.manifest = self.channel / "manifest.json"
        self.data = {"schema":1,"model":"BRY88BBA15G","channel":"dev","build":1,
          "components":{"mcu":{"version":"0.0.0-abcdef","size":421888,
          "sha256":hashlib.sha256(self.asset.read_bytes()).hexdigest(),"url":"build-1/screen.bin"}}}
        self.write()
    def tearDown(self):
        self.temp.cleanup()
    def write(self):
        self.manifest.write_text(json.dumps(self.data),encoding="utf-8")
    def test_valid_mcu_catalog(self):
        self.assertEqual(validate_manifest(self.manifest)["build"],1)
    def test_rejects_wrong_model(self):
        self.data["model"]="other";self.write()
        with self.assertRaises(ValueError): validate_manifest(self.manifest)
    def test_rejects_traversal(self):
        self.data["components"]["mcu"]["url"]="../screen.bin";self.write()
        with self.assertRaises(ValueError): validate_manifest(self.manifest)
    def test_rejects_hash_mismatch(self):
        self.data["components"]["mcu"]["sha256"]="0"*64;self.write()
        with self.assertRaises(ValueError): validate_manifest(self.manifest)
    def test_rejects_non_exact_mcu_size(self):
        self.data["components"]["mcu"]["size"]=421887;self.write()
        with self.assertRaises(ValueError): validate_manifest(self.manifest)
    def test_raw_esp_is_dev_download_only(self):
        raw=self.asset.parent/"firmware.ota.bin.raw"
        raw.write_bytes(b"\xe9"+bytes(127))
        entry={"version":"1.0.0-test","size":128,"sha256":hashlib.sha256(raw.read_bytes()).hexdigest(),"url":"build-1/firmware.ota.bin.raw","format":"raw"}
        self.data["components"]["esp32"]=entry;self.write()
        self.assertEqual(validate_manifest(self.manifest)["components"]["esp32"]["format"],"raw")
        for channel in ("stable","beta"):
            dst=self.root/"g3"/channel
            import shutil
            shutil.copytree(self.channel,dst)
            self.data["channel"]=channel
            (dst/"manifest.json").write_text(json.dumps(self.data))
            with self.assertRaises(ValueError): validate_manifest(dst/"manifest.json")
        self.data["channel"]="dev";entry["format"]="signed";self.write()
        with self.assertRaises(ValueError): validate_manifest(self.manifest)
if __name__=="__main__": unittest.main()
