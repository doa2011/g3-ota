#!/usr/bin/env python3
"""Manually build and publish an exact G3 pair already merged into main.

No private signing key leaves the source repository. Only Dev is supported.
Cross-repo token needs Actions write and Contents read on the two source repos.
"""
import argparse
import base64
import concurrent.futures
import hashlib
import json
import os
import re
import subprocess
import tempfile
import time
import urllib.parse
from pathlib import Path

from sync_dev import ESP, MCU, HEX, exact_pair, verified_binary, require, api as public_api, asset
from g3_signing import verify

BRANCH = re.compile(r"^(?:main|dev|(?:feature|hotfix|fix|release)/[A-Za-z0-9._/-]+)$")
BUILD_ESP = "build.yml"
BUILD_MCU = "test.yml"
EXPORT = "g3-manual-export.yml"

def gh(*args):
    return subprocess.check_output(["gh", *args], text=True)

def api(repo, path):
    return json.loads(gh("api", f"repos/{repo}/{path}"))

def branch_sha(repo, ref):
    require(BRANCH.fullmatch(ref) and ".." not in ref and "//" not in ref, "unsupported source branch")
    result = api(repo, "branches/" + urllib.parse.quote(ref, safe=""))
    sha = result["commit"]["sha"]
    require(HEX.fullmatch(sha), "invalid source commit")
    return sha

def merged(repo, sha):
    data = api(repo, f"compare/{sha}...main")
    require(data["status"] in ("ahead", "identical") and data["behind_by"] == 0,
            f"{repo}: {sha} is not in main; merge/accept it first")

def lock(sha):
    data = api(ESP, "contents/screen-source.lock.json?ref=" + sha)
    value = json.loads(base64.b64decode(data["content"]))
    require(value["repository"] == MCU and HEX.fullmatch(value["commit"]), "invalid MCU source lock")
    return value["commit"]

def choose_mcu_branch(expected, requested, branches):
    if requested:
        require(branches.get(requested) == expected, "specified MCU branch does not match ESP32 screen-source.lock.json")
        return requested
    for ref in ("main", "feature/g3-sense-home-bindings-20261201"):
        if branches.get(ref) == expected:
            return ref
    matches = sorted(k for k,v in branches.items() if v == expected and BRANCH.fullmatch(k))
    require(bool(matches), "no branch points to the exact locked MCU commit; create an approved build branch at that commit")
    return matches[0]

def resolve(esp_ref, mcu_ref):
    esp_sha = branch_sha(ESP, esp_ref)
    mcu_sha = lock(esp_sha)
    merged(ESP, esp_sha)
    merged(MCU, mcu_sha)
    branches = {}
    for page in range(1,11):
        batch = api(MCU, f"branches?per_page=100&page={page}")
        branches.update({x["name"]:x["commit"]["sha"] for x in batch})
        if len(batch) < 100:
            break
    mcu_ref = choose_mcu_branch(mcu_sha, mcu_ref, branches)
    require(branch_sha(MCU, mcu_ref) == mcu_sha, "MCU branch moved")
    return esp_ref, esp_sha, mcu_ref, mcu_sha

def runs(repo, workflow, ref):
    q = urllib.parse.urlencode({"branch": ref, "event": "workflow_dispatch", "per_page": 50})
    return api(repo, f"actions/workflows/{workflow}/runs?{q}")["workflow_runs"]

def dispatch(repo, workflow, ref, expected, inputs):
    require(branch_sha(repo, ref) == expected, f"{repo}: branch moved before dispatch")
    before = {r["id"] for r in runs(repo, workflow, ref)}
    args = ["workflow","run",workflow,"--repo",repo,"--ref",ref]
    for k,v in inputs.items():
        args += ["-f", f"{k}={v}"]
    subprocess.run(["gh",*args], check=True)
    deadline = time.monotonic()+180
    while time.monotonic() < deadline:
        new = [r for r in runs(repo,workflow,ref) if r["id"] not in before and r["head_sha"] == expected
               and (r.get("head_repository") or {}).get("full_name") == repo
               and r.get("event") == "workflow_dispatch"]
        if inputs.get("request_id"):
            new = [r for r in new if r.get("display_title") == "Manual G3 export " + inputs["request_id"]]
        require(len(new) <= 1, "ambiguous concurrent workflow dispatch; refusing to pick an arbitrary run")
        if new:
            run = new[0]
            print(f"{repo}/{workflow}: {run['html_url']}", flush=True)
            return run["id"]
        time.sleep(5)
    raise TimeoutError(f"no exact new workflow run found: {repo}/{workflow}")

def wait(repo, run_id, expected, timeout=7200):
    end = time.monotonic()+timeout
    last = None
    while time.monotonic() < end:
        run = api(repo, f"actions/runs/{run_id}")
        require(run["head_sha"] == expected and run["event"] == "workflow_dispatch"
                and run["head_repository"]["full_name"] == repo, "run identity changed")
        state = (run["status"],run.get("conclusion"))
        if state != last:
            print(f"{repo} #{run_id}: {state}", flush=True); last = state
        if state[0] == "completed":
            require(state[1] == "success", f"{repo} #{run_id} failed: {state[1]}")
            return
        time.sleep(20)
    raise TimeoutError(f"workflow timed out: {repo} #{run_id}; no catalog change")

def export(repo, source_ref, sha, run_id, mcu_sha, request):
    main = branch_sha(repo, "main")
    inputs = {"source_branch":source_ref, "source_commit":sha,"source_run_id":str(run_id),
              "request_id":request}
    if repo == ESP:
        inputs["mcu_commit"] = mcu_sha
    export_run = dispatch(repo, EXPORT, "main", main, inputs)
    wait(repo, export_run, main, 1800)

def compare_ci(repo, run_id, meta, binary, name):
    """Existing immutable exports may be reused only if fresh CI bytes agree."""
    with tempfile.TemporaryDirectory() as tmp:
        subprocess.run(["gh","run","download",str(run_id),"--repo",repo,
                        "--name",name,"--dir",tmp],check=True)
        fresh = (Path(tmp)/meta["file"]).read_bytes()
        require(fresh == binary, "fresh CI differs from immutable export; use a new source commit")
        require(hashlib.sha256(fresh).hexdigest() == meta["sha256"], "fresh artifact digest mismatch")

def execute(esp_ref, mcu_ref, preflight, output):
    e_ref,e_sha,m_ref,m_sha = resolve(esp_ref,mcu_ref)
    print(f"ESP32 {e_ref} {e_sha}\nMCU {m_ref} {m_sha}",flush=True)
    if preflight:
        return
    require(os.environ.get("G3_CI_DISPATCH_TOKEN"), "configure G3_CI_DISPATCH_TOKEN first")
    require(os.environ.get("GH_TOKEN") == os.environ.get("G3_CI_DISPATCH_TOKEN"), "use cross-repo token for orchestration")
    # Dispatch both, then wait for both. Do not export either if a build fails.
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        ef=pool.submit(dispatch,ESP,BUILD_ESP,e_ref,e_sha,{"runner":"github-hosted"})
        mf=pool.submit(dispatch,MCU,BUILD_MCU,m_ref,m_sha,{})
        er,mr=ef.result(),mf.result()
        ef=pool.submit(wait,ESP,er,e_sha)
        mf=pool.submit(wait,MCU,mr,m_sha)
        ef.result();mf.result()
    merged(ESP,e_sha);merged(MCU,m_sha)
    request=os.environ["GITHUB_RUN_ID"]+"-"+os.environ["GITHUB_RUN_ATTEMPT"]
    export(MCU,m_ref,m_sha,mr,m_sha,request)
    export(ESP,e_ref,e_sha,er,m_sha,request)
    e,el,m,ml=exact_pair(e_sha,m_sha)
    eb=verified_binary(ESP,el,e);mb=verified_binary(MCU,ml,m)
    compare_ci(ESP,er,e,eb,"daikin-g3-firmware")
    compare_ci(MCU,mr,m,mb,"screen-mcu-firmware")
    signed=public_api(ESP,"releases/tags/g3-dev-signed-"+e_sha)
    require(signed["prerelease"] and not signed["draft"],"signed release is incomplete")
    verify(asset(ESP,signed,"daikin_BRY88BBA15G.ota.bin.signed",0x1e0000+192),commit=e_sha,image=eb)
    with open(output,"a") as f:
        f.write(f"esp_commit={e_sha}\nmcu_commit={m_sha}\nesp_run={er}\nmcu_run={mr}\n")
    print("Verified both fresh CI binaries and exact signature. Ready for Pages.",flush=True)

if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--esp-ref",default="main")
    p.add_argument("--mcu-ref",default="")
    p.add_argument("--preflight",action="store_true")
    p.add_argument("--output",default=os.environ.get("GITHUB_OUTPUT",""))
    a=p.parse_args()
    execute(a.esp_ref,a.mcu_ref,a.preflight,a.output)
