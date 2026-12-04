import sys
from pathlib import Path
from unittest import TestCase, mock
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"scripts"))
import latest_ci as c

class LatestCITests(TestCase):
    def run_item(self,ident=1,**kw):
        return dict(id=ident,run_number=ident,path=".github/workflows/release.yml",
                    status="completed",conclusion="success",event="push",
                    head_repository={"full_name":c.FRONTEND},head_branch="feature/test",
                    head_sha="a"*40,html_url="https://github.com/test/run",**kw)
    def test_select_newest_usable_artifact(self):
        newer=self.run_item(2);older=self.run_item(1)
        with mock.patch.object(c.m,"api",side_effect=[{"workflow_runs":[older,newer]},
                {"artifacts":[{"name":c.FRONTEND_ARTIFACT,"expired":True,"size_in_bytes":1}]},
                {"artifacts":[{"name":c.FRONTEND_ARTIFACT,"expired":False,"size_in_bytes":1}]}]):
            self.assertEqual(c.select_run(c.FRONTEND,"release.yml",c.FRONTEND_ARTIFACT)["id"],1)
    def test_reject_pr_or_wrong_commit(self):
        for field,value in [("event","pull_request"),("head_sha","b"*40),("head_repository",{"full_name":"other/repo"}),("conclusion","failure")]:
            run=self.run_item();run[field]=value
            with mock.patch.object(c.m,"api",return_value={"workflow_runs":[run]}):
                with self.assertRaises(ValueError):
                    c.select_run(c.FRONTEND,"release.yml",c.FRONTEND_ARTIFACT,sha="a"*40)
