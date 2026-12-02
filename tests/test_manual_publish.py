import json
import sys
import tempfile
from pathlib import Path
from unittest import TestCase, mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import manual_publish as m
import sync_dev as s

class ManualPublishTests(TestCase):
    def test_exact_locked_ref(self):
        self.assertEqual(m.choose_mcu_branch("a","",{"main":"b","feature/g3-sense-home-bindings-20261201":"a"}),"feature/g3-sense-home-bindings-20261201")
        with self.assertRaises(ValueError):
            m.choose_mcu_branch("a","main",{"main":"b"})
        with self.assertRaises(ValueError):
            m.choose_mcu_branch("a","",{"main":"b"})
    def test_reject_unmerged_source(self):
        with mock.patch.object(m,"api",return_value={"status":"diverged","behind_by":1}):
            with self.assertRaises(ValueError):
                m.merged(m.ESP,"a"*40)
    def test_exact_pair_never_falls_back(self):
        e="a"*40;mu="b"*40
        with mock.patch.object(s,"api",side_effect=[{"id":1},{"id":2}]), mock.patch.object(s,"metadata",side_effect=[{"screen_lock":{"repository":s.MCU,"commit":"c"*40}},{}]):
            with self.assertRaises(ValueError):
                s.exact_pair(e,mu)
        with mock.patch.object(s,"api",side_effect=[{"id":1},{"id":2}]), mock.patch.object(s,"metadata",side_effect=[{"screen_lock":{"repository":s.MCU,"commit":mu}},{"commit":mu}]):
            self.assertEqual(s.exact_pair(e,mu)[2]["commit"],mu)
    def test_failed_build_stops(self):
        with mock.patch.object(m,"api",return_value={"head_sha":"a"*40,"event":"workflow_dispatch","head_repository":{"full_name":m.ESP},"status":"completed","conclusion":"failure"}):
            with self.assertRaises(ValueError):
                m.wait(m.ESP,1,"a"*40)
    def test_manual_export_not_automatic_until_published(self):
        meta={"commit":"a"*40,"manual_only":True}
        self.assertFalse(s.eligible_automatic(meta,"esp32"))
        self.assertFalse(s.eligible_automatic(meta,"esp32",{"esp32_commit":"b"*40}))
        self.assertTrue(s.eligible_automatic(meta,"esp32",{"esp32_commit":"a"*40}))
        self.assertTrue(s.eligible_automatic({"commit":"a"*40},"esp32"))
    def test_mcu_reused_when_current_manifest_matches(self):
        with tempfile.TemporaryDirectory() as tmp:
            p=Path(tmp)/"manifest.json"
            p.write_text(json.dumps({"compatibility":{"mcu_commit":"a"*40}}))
            self.assertFalse(m.should_build_mcu("a"*40,p))
            self.assertTrue(m.should_build_mcu("b"*40,p))
    def test_mcu_build_required_without_current_manifest(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertTrue(m.should_build_mcu("a"*40,Path(tmp)/"missing.json"))
