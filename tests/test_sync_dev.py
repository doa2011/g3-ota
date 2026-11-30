import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
from sync_dev import choose,MCU
class PairTests(unittest.TestCase):
    def test_newest_compatible_and_no_pr_merge(self):
        a,b="a"*40,"b"*40
        def esp(run,sha):
            return {"tag_name":"g3-dev-esp32-"+sha,"draft":False,"prerelease":True,"meta":{"run_id":run,"screen_lock":{"repository":MCU,"commit":sha}}}
        releases=[esp(22,a),esp(21,b)]
        m={"meta":{"commit":b}}
        pair=choose(releases,lambda sha:m if sha==b else None,lambda repo,kind,release:release["meta"])
        self.assertEqual(pair[0]["run_id"],21)
        self.assertIsNone(choose(releases,lambda sha:None,lambda repo,kind,release:release["meta"]))
    def test_wrong_mcu_is_rejected(self):
        a="a"*40
        e={"tag_name":"g3-dev-esp32-"+a,"draft":False,"prerelease":True,"meta":{"run_id":1,"screen_lock":{"repository":MCU,"commit":a}}}
        with self.assertRaises(ValueError): choose([e],lambda sha:{"meta":{"commit":"b"*40}},lambda repo,kind,release:release["meta"])
