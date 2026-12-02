import sys
from pathlib import Path
from unittest import TestCase, mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import prepare_frontend_lock as p

class AutoLockTests(TestCase):
    def setUp(self):
        self.base="b"*40;self.head="a"*40
        self.pr={"number":32,"head":{"sha":self.head,"ref":"hotfix/test"},"base":{"sha":self.base}}
    def run_item(self, workflow="build.yml", **changes):
        r={"id":1,"run_number":1,"event":"pull_request","head_sha":self.head,"head_branch":"hotfix/test",
           "head_repository":{"full_name":p.FIRMWARE},"path":".github/workflows/"+workflow,
           "pull_requests":[{"number":32,"head":{"sha":self.head},"base":{"sha":self.base,"ref":"main"}}],
           "status":"completed","conclusion":"success"}
        r.update(changes);return r
    def test_exact_pr_workflows(self):
        runs=[self.run_item(x) for x in p.LOCK_WORKFLOWS]
        self.assertEqual(set(p.select_lock_checks(runs,self.pr)),set(p.LOCK_WORKFLOWS))
    def test_wrong_source_not_accepted(self):
        for changes in ({"event":"push"},{"head_sha":"c"*40},{"head_repository":{"full_name":"other/repo"}},
                        {"pull_requests":[]},{"head_branch":"main"}):
            self.assertEqual(p.select_lock_checks([self.run_item(**changes)],self.pr),{})
    def test_newer_failed_check_not_hidden(self):
        runs=[self.run_item(),self.run_item(id=2,run_number=2,conclusion="failure")]
        self.assertEqual(p.select_lock_checks(runs,self.pr)["build.yml"]["conclusion"],"failure")
    def test_reject_multi_file_pr(self):
        front="f"*40
        pr={"number":32,"state":"open","draft":False,"changed_files":2,
            "base":{"ref":"main","sha":self.base},"head":{"sha":self.head,"ref":"hotfix/g3-frontend-lock-"+front[:12],
            "repo":{"full_name":p.FIRMWARE}}}
        with mock.patch.object(p,"branch_head",return_value=self.base),mock.patch.object(p,"request",side_effect=[pr,[{"filename":"frontend.lock.json","status":"modified"},{"filename":"evil.py","status":"added"}]]):
            with self.assertRaisesRegex(ValueError,"only frontend.lock"):
                p.checked_pr("https://github.com/"+p.FIRMWARE+"/pull/32",{"commit":front},self.base)
