import io, json, sys, tarfile, hashlib
from pathlib import Path
from unittest import TestCase
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import prepare_frontend_lock as p

class FrontendLockTests(TestCase):
    def test_merge_only_frontend_advance_requires_equal_trees(self):
        old,new="a"*40,"b"*40
        def request(path):
            if "/compare/" in path: return {"status":"ahead","behind_by":0,"ahead_by":2,"files":[]}
            return {"tree":{"sha":"c"*40}}
        with patch.object(p,"request",side_effect=request):
            self.assertEqual(p.changed_frontend_paths(old,new),[])
        def mismatch(path):
            result=request(path)
            if "/git/commits/" in path and path.endswith(new): result={"tree":{"sha":"d"*40}}
            return result
        with patch.object(p,"request",side_effect=mismatch):
            with self.assertRaisesRegex(ValueError,"omitted changed paths"):
                p.changed_frontend_paths(old,new)
    def test_docs_only_does_not_rebuild(self):
        for path in ("README.md","docs/usage.md","LICENSE"):
            self.assertFalse(p.build_relevant(path),path)
    def test_ui_and_build_inputs_rebuild(self):
        for path in ("frontend/src/app.js","frontend/package-lock.json","tools/build_release.py","vite.config.js",".github/workflows/release.yml"):
            self.assertTrue(p.build_relevant(path),path)
    def test_safe_archive_and_embedded_hashes(self):
        files={"index.html":b"<html>ok</html>"}
        manifest={"schema":1,"repository":p.FRONTEND,"commit":"a"*40,"files":{k:hashlib.sha256(v).hexdigest() for k,v in files.items()}}
        buf=io.BytesIO()
        with tarfile.open(fileobj=buf,mode="w:gz") as tar:
            for name,data in files.items():
                info=tarfile.TarInfo(name);info.size=len(data);tar.addfile(info,io.BytesIO(data))
            data=json.dumps(manifest).encode();info=tarfile.TarInfo("manifest.json");info.size=len(data);tar.addfile(info,io.BytesIO(data))
        p.verify_archive(buf.getvalue(),{"repository":p.FRONTEND,"commit":"a"*40})
    def test_reject_path_traversal(self):
        buf=io.BytesIO()
        with tarfile.open(fileobj=buf,mode="w:gz") as tar:
            data=b"x";info=tarfile.TarInfo("../escape");info.size=1;tar.addfile(info,io.BytesIO(data))
        with self.assertRaises(ValueError):
            p.verify_archive(buf.getvalue(),{"repository":p.FRONTEND,"commit":"a"*40})
