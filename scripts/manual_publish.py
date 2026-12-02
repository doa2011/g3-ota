#!/usr/bin/env python3
"""Manually build and publish an exact G3 pair already merged into main."""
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
import urllib.error
from pathlib import Path

from sync_dev import ESP, MCU, HEX, HASH, exact_pair, verified_binary, require, api as public_api, asset, metadata
from g3_signing import verify

FRONTEND = "doa2011/iotcloud-community-frontend"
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


def locked_frontend(sha):
    data = api(ESP, "contents/frontend.lock.json?ref=" + sha)
    lock = json.loads(base64.b64decode(data["content"]))
    require(lock.get("repository") == FRONTEND
            and HEX.fullmatch(lock.get("commit", ""))
            and lock.get("release") == "frontend-" + lock["commit"]
            and lock.get("asset") == "frontend.tar.gz"
            and HASH.fullmatch(lock.get("sha256", "")), "invalid frontend lock in selected ESP32 source")
    return lock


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
    frontend_lock = locked_frontend(esp_sha)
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
    return esp_ref, esp_sha, mcu_ref, mcu_sha, frontend_lock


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


def should_build_mcu(target_commit, manifest_path=None):
    path = Path(manifest_path) if manifest_path else Path(__file__).resolve().parents[1] / "site/g3/dev/manifest.json"
    if not path.is_file():
        return True
    current = json.loads(path.read_text()).get("compatibility", {}).get("mcu_commit")
    return current != target_commit



def exact_existing_export(repo,kind,sha):
    try:
        release=public_api(repo,f"releases/tags/g3-dev-{kind}-{sha}")
    except urllib.error.HTTPError as e:
        if e.code==404:
            return None
        raise
    meta=metadata(repo,kind,release)
    run=api(repo,f"actions/runs/{meta['run_id']}")
    expected=BUILD_ESP if kind=="esp32" else BUILD_MCU
    require(run["head_sha"]==sha and run["head_repository"]["full_name"]==repo
            and run["head_branch"]==meta["branch"] and run["path"].split("@")[0]==".github/workflows/"+expected
            and run["event"] in ("push","workflow_dispatch") and run["status"]=="completed"
            and run["conclusion"]=="success","existing immutable release CI evidence mismatch")
    verified_binary(repo,release,meta)
    return meta

def use_main_push_ci(ref,sha):
    if ref!="main":
        return None
    # Merging the lock PR triggers main CI. Reuse that exact build rather
    # than dispatching another potentially non-reproducible build.
    deadline=time.monotonic()+120
    run=None
    while time.monotonic()<deadline:
        response=api(ESP,"actions/workflows/build.yml/runs?branch=main&event=push&per_page=50")
        candidates=[r for r in response["workflow_runs"] if r["head_sha"]==sha
                    and r["head_repository"]["full_name"]==ESP and r["event"]=="push"
                    and r["path"].split("@")[0]==".github/workflows/build.yml"]
        if candidates:
            run=max(candidates,key=lambda r:(r["run_number"],r.get("run_attempt",1)))
            break
        time.sleep(5)
    if run is None:
        return None
    rid=run["id"]
    deadline=time.monotonic()+7200
    while time.monotonic()<deadline:
        run=api(ESP,f"actions/runs/{rid}")
        require(run["head_sha"]==sha and run["head_repository"]["full_name"]==ESP
                and run["head_branch"]=="main" and run["event"]=="push"
                and run["path"].split("@")[0]==".github/workflows/build.yml","main CI identity mismatch")
        if run["status"]=="completed":
            require(run["conclusion"]=="success",f"main CI failed: {run['html_url']}")
            arts=api(ESP,f"actions/runs/{rid}/artifacts")["artifacts"]
            if not any(a["name"]=="daikin-g3-firmware" and not a["expired"] for a in arts):
                return None
            print(f"Reuse exact main CI: {run['html_url']}",flush=True)
            return rid
        time.sleep(20)
    raise TimeoutError("exact main CI timed out")

def execute(esp_ref, mcu_ref, preflight, output):
    e_ref,e_sha,m_ref,m_sha,frontend_lock = resolve(esp_ref,mcu_ref)
    if os.environ.get("EXPECTED_ESP_MAIN"):
        require(branch_sha(ESP,"main")==os.environ["EXPECTED_ESP_MAIN"],"ESP32 main moved after frontend lock verification")
    if os.environ.get("EXPECTED_FRONTEND_COMMIT"):
        require(frontend_lock["commit"]==os.environ["EXPECTED_FRONTEND_COMMIT"] and frontend_lock["sha256"]==os.environ["EXPECTED_FRONTEND_SHA256"],"selected ESP32 lock differs from verified frontend; use current main")
    mcu_built = should_build_mcu(m_sha)
    print(f"ESP32 {e_ref} {e_sha}\nMCU {m_ref} {m_sha} ({'build' if mcu_built else 'reuse verified Dev binary'})\n"
          f"Frontend {frontend_lock['commit']} sha256={frontend_lock['sha256']}",flush=True)
    if preflight:
        return
    require(os.environ.get("G3_CI_DISPATCH_TOKEN"), "configure G3_CI_DISPATCH_TOKEN first")
    require(os.environ.get("GH_TOKEN") == os.environ.get("G3_CI_DISPATCH_TOKEN"), "use cross-repo token for orchestration")
    existing=exact_existing_export(ESP,"esp32",e_sha)
    if existing:
        require(existing["frontend_lock"]==frontend_lock and existing["screen_lock"]["commit"]==m_sha,"immutable ESP32 export lock mismatch")
    # Prefer the exact already-exported build, or main push CI after a lock merge.
    # Dispatch fresh CI only if neither is available.
    with concurrent.futures.ThreadPoolExecutor(max_workers=2) as pool:
        ef=pool.submit(use_main_push_ci,e_ref,e_sha) if not existing else None
        mf=pool.submit(dispatch,MCU,BUILD_MCU,m_ref,m_sha,{}) if mcu_built else None
        er=existing["run_id"] if existing else ef.result()
        dispatched=not er
        if dispatched: er=dispatch(ESP,BUILD_ESP,e_ref,e_sha,{"runner":"github-hosted"})
        mr=mf.result() if mf else None
        ef=pool.submit(wait,ESP,er,e_sha) if dispatched else None
        mf=pool.submit(wait,MCU,mr,m_sha) if mr else None
        if ef: ef.result()
        if mf:
            mf.result()
    merged(ESP,e_sha);merged(MCU,m_sha)
    request=os.environ["GITHUB_RUN_ID"]+"-"+os.environ["GITHUB_RUN_ATTEMPT"]
    if mcu_built:
        export(MCU,m_ref,m_sha,mr,m_sha,request)
    export(ESP,existing['branch'] if existing else e_ref,e_sha,er,m_sha,request)
    e,el,m,ml=exact_pair(e_sha,m_sha)
    require(e.get("frontend_lock")==frontend_lock,"export frontend lock differs from source")
    eb=verified_binary(ESP,el,e);mb=verified_binary(MCU,ml,m)
    require(e["run_id"]==er,"immutable export belongs to a different CI run")
    if not existing: compare_ci(ESP,er,e,eb,"daikin-g3-firmware")
    if mcu_built:
        compare_ci(MCU,mr,m,mb,"screen-mcu-firmware")
    else:
        current=json.loads((Path(__file__).resolve().parents[1]/"site/g3/dev/manifest.json").read_text())
        require(current["compatibility"]["mcu_commit"]==m_sha and current["components"]["mcu"]["sha256"]==m["sha256"],"reused MCU differs from published MCU")
        mr=m["run_id"]
    signed=public_api(ESP,"releases/tags/g3-dev-signed-"+e_sha)
    require(signed["prerelease"] and not signed["draft"],"signed release is incomplete")
    verify(asset(ESP,signed,"daikin_BRY88BBA15G.ota.bin.signed",0x1e0000+192),commit=e_sha,image=eb)
    with open(output,"a") as f:
        f.write(f"esp_commit={e_sha}\nmcu_commit={m_sha}\nesp_run={er}\nmcu_run={mr}\n"
                f"frontend_commit={frontend_lock['commit']}\nfrontend_sha256={frontend_lock['sha256']}\n"
                f"mcu_built={str(mcu_built).lower()}\n")
    print("Verified exact frontend, exact ESP32 CI, compatible MCU binary and ESP32 signature. Ready for Pages.",flush=True)


if __name__ == "__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--esp-ref",default="main")
    p.add_argument("--mcu-ref",default="")
    p.add_argument("--preflight",action="store_true")
    p.add_argument("--output",default=os.environ.get("GITHUB_OUTPUT",""))
    a=p.parse_args()
    execute(a.esp_ref,a.mcu_ref,a.preflight,a.output)
