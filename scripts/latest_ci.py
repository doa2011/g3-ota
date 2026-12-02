#!/usr/bin/env python3
"""Select exact successful, same-repository CI evidence for G3 testing/release."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import time
import urllib.parse

import manual_publish as m
import prepare_frontend_lock as front

FRONTEND=front.FRONTEND
FIRMWARE_ARTIFACT="daikin-g3-firmware"
MCU_ARTIFACT="screen-mcu-firmware"
FRONTEND_ARTIFACT="frontend-release"

def select_run(repo, workflow, artifact, branch="", sha="", run_id=""):
    """Newest completed success with a live expected artifact; never PR merge refs."""
    if run_id:
        m.require(str(run_id).isdecimal(),"invalid requested CI run id")
        runs=[m.api(repo,"actions/runs/"+str(run_id))]
    else:
        query={"per_page":100,"status":"success"}
        if branch: query["branch"]=branch
        if sha: query["head_sha"]=sha
        runs=m.api(repo,"actions/runs?"+urllib.parse.urlencode(query))["workflow_runs"]
    runs=sorted(runs,key=lambda r:r.get("run_number",0),reverse=True)
    for r in runs:
        if not (r.get("path","").split("@")[0]==".github/workflows/"+workflow
                and r.get("status")=="completed" and r.get("conclusion")=="success"
                and r.get("event") in ("push","workflow_dispatch")
                and (r.get("head_repository") or {}).get("full_name")==repo
                and m.HEX.fullmatch(r.get("head_sha",""))
                and (not branch or r["head_branch"]==branch)
                and (not sha or r["head_sha"]==sha)):
            continue
        arts=m.api(repo,f"actions/runs/{r['id']}/artifacts")["artifacts"]
        matches=[a for a in arts if a["name"]==artifact and not a["expired"] and a["size_in_bytes"]>0]
        if len(matches)==1:
            print(f"{repo}: {r['head_sha']} via {r['html_url']}",flush=True)
            return r
    raise ValueError(f"No eligible successful {workflow} CI with live {artifact}; branch={branch}, sha={sha}, run={run_id}")

def download(repo,run,artifact,dest):
    subprocess.run(["gh","run","download",str(run["id"]),"--repo",repo,"--name",artifact,"--dir",str(dest)],check=True)

def candidate_frontend(run, dest):
    download(FRONTEND,run,FRONTEND_ARTIFACT,dest)
    lock=json.loads((dest/"frontend.lock.json").read_text())
    archive=(dest/"frontend.tar.gz").read_bytes()
    m.require(lock.get("schema")==1 and lock.get("repository")==FRONTEND
              and lock.get("commit")==run["head_sha"] and lock.get("release")=="frontend-"+run["head_sha"]
              and lock.get("asset")=="frontend.tar.gz" and hashlib.sha256(archive).hexdigest()==lock.get("sha256"),
              "CI frontend artifact identity/hash mismatch")
    front.verify_archive(archive,lock)
    return lock

def create_candidate(base, lock):
    """Only change dependency lock on an isolated feature branch, never main."""
    branch=f"feature/g3-ci-test-{os.environ['GITHUB_RUN_ID']}-{os.environ['GITHUB_RUN_ATTEMPT']}"
    parent=front.request(f"/repos/{m.ESP}/git/commits/{base}")
    tree=front.request(f"/repos/{m.ESP}/git/trees","POST",{
        "base_tree":parent["tree"]["sha"],
        "tree":[{"path":"frontend.lock.json","mode":"100644","type":"blob","content":json.dumps(lock,indent=2)+"\n"}]
    })["sha"]
    commit=front.request(f"/repos/{m.ESP}/git/commits","POST",{
        "message":"test(g3): pin exact successful frontend CI for hardware test",
        "tree":tree,"parents":[base]
    })["sha"]
    front.request(f"/repos/{m.ESP}/git/refs","POST",{"ref":"refs/heads/"+branch,"sha":commit})
    return branch,commit

def test_build(args):
    er=select_run(m.ESP,m.BUILD_ESP,FIRMWARE_ARTIFACT,args.esp32_branch,run_id=args.esp32_run_id)
    m.merged(m.ESP,er["head_sha"])
    fr=select_run(FRONTEND,"release.yml",FRONTEND_ARTIFACT,args.frontend_branch,run_id=args.frontend_run_id)
    mr=select_run(m.MCU,m.BUILD_MCU,MCU_ARTIFACT,sha=m.lock(er["head_sha"]),run_id=args.mcu_run_id)
    m.merged(m.MCU,mr["head_sha"])
    with tempfile.TemporaryDirectory() as tmp:
        lock=candidate_frontend(fr,Path(tmp))
    if args.preflight:
        print(json.dumps({"frontend":lock,"esp32_base":er["head_sha"],"mcu":mr["head_sha"]},indent=2))
        return
    dest=Path("candidate-output");dest.mkdir(exist_ok=True)
    # A new source commit avoids version collisions with immutable existing releases.
    branch,sha=create_candidate(er["head_sha"],lock)
    run=m.dispatch(m.ESP,m.BUILD_ESP,branch,sha,{"runner":"github-hosted"})
    m.wait(m.ESP,run,sha)
    built=select_run(m.ESP,m.BUILD_ESP,FIRMWARE_ARTIFACT,sha=sha,run_id=str(run))
    download(m.ESP,built,FIRMWARE_ARTIFACT,dest/"esp32")
    download(m.MCU,mr,MCU_ARTIFACT,dest/"mcu")
    info=json.loads((dest/"esp32"/"manifest-daikin-g3.json").read_text())
    m.require(info["hardware_model"]=="BRY88BBA15G" and info["variants"]["auto"]["version"]["git_commit"]==sha
              and info["frontend"]["commit"]==lock["commit"] and info["frontend"]["sha256"]==lock["sha256"],
              "compiled firmware does not contain exact selected frontend")
    provenance={"frontend_run":fr["id"],"frontend_lock":lock,"esp32_base_run":er["id"],
                "esp32_build_run":run,"esp32_commit":sha,"mcu_run":mr["id"],"mcu_commit":mr["head_sha"],
                "branch":branch,"publication":"local unsigned test only; no automatic merge/signing"}
    (dest/"selection.json").write_text(json.dumps(provenance,indent=2)+"\n")
    summary(f"Test build: ESP32 [{sha[:7]}](https://github.com/{m.ESP}/actions/runs/{run}), "
            f"frontend [{lock['commit'][:7]}]({fr['html_url']}), MCU [{mr['head_sha'][:7]}]({mr['html_url']}). "
            "Download the candidate artifact and use local unsigned upgrade; no main merge or Dev catalog change.")

def summary(message):
    print(message,flush=True)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as f:f.write(message+"\n")

def publish_ci(args):
    er=select_run(m.ESP,m.BUILD_ESP,FIRMWARE_ARTIFACT,args.esp32_branch,run_id=args.esp32_run_id)
    sha=er["head_sha"];mu=m.lock(sha);lock=m.locked_frontend(sha)
    m.merged(m.ESP,sha);m.merged(m.MCU,mu)
    mr=select_run(m.MCU,m.BUILD_MCU,MCU_ARTIFACT,sha=mu,run_id=args.mcu_run_id)
    # A release must use the frontend embedded in the selected ESP32 CI, not
    # independently choose a newer frontend and falsely claim it is embedded.
    if args.frontend_run_id or args.frontend_branch:
        fr=select_run(FRONTEND,"release.yml",FRONTEND_ARTIFACT,args.frontend_branch,run_id=args.frontend_run_id)
        m.require(fr["head_sha"]==lock["commit"],"selected frontend is not embedded in this ESP32 CI; use test_build first")
    front.release_lock(lock["commit"])
    if args.preflight:
        summary(f"Publish candidate: ESP32 {er['html_url']}, MCU {mr['html_url']}; locked frontend {lock['commit']}")
        return
    req=os.environ["GITHUB_RUN_ID"]+"-"+os.environ["GITHUB_RUN_ATTEMPT"]
    m.export(m.MCU,mr["head_branch"],mu,mr["id"],mu,req)
    m.export(m.ESP,er["head_branch"],sha,er["id"],mu,req)
    e,el,mc,ml=m.exact_pair(sha,mu)
    m.require(e["frontend_lock"]==lock,"export frontend mismatch")
    eb=m.verified_binary(m.ESP,el,e);mb=m.verified_binary(m.MCU,ml,mc)
    # If an existing immutable release differs from a later build of the same
    # source, fail safely. Never overwrite signed bytes or mislabel provenance.
    m.compare_ci(m.ESP,er["id"],e,eb,FIRMWARE_ARTIFACT)
    m.compare_ci(m.MCU,mr["id"],mc,mb,MCU_ARTIFACT)
    signed=m.public_api(m.ESP,"releases/tags/g3-dev-signed-"+sha)
    m.require(signed["prerelease"] and not signed["draft"],"signed release incomplete")
    m.verify(m.asset(m.ESP,signed,"daikin_BRY88BBA15G.ota.bin.signed",0x1e0000+192),commit=sha,image=eb)
    with open(os.environ["GITHUB_OUTPUT"],"a") as f:
        for k,v in {"esp_commit":sha,"mcu_commit":mu,"esp_run":er["id"],"mcu_run":mr["id"],
                    "frontend_commit":lock["commit"],"frontend_sha256":lock["sha256"],"mcu_built":"false"}.items():
            f.write(f"{k}={v}\n")
    summary(f"Verified signed CI pair: {er['html_url']} + {mr['html_url']}; ready for Dev deployment.")

if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--mode",choices=["test_build","publish_ci"],default="test_build")
    p.add_argument("--esp32-branch",default="main")
    p.add_argument("--frontend-branch",default="")
    p.add_argument("--frontend-run-id",default="")
    p.add_argument("--esp32-run-id",default="")
    p.add_argument("--mcu-run-id",default="")
    p.add_argument("--preflight",action="store_true")
    args=p.parse_args()
    if not args.preflight:
        m.require(os.environ.get("G3_CI_DISPATCH_TOKEN") and os.environ.get("GH_TOKEN")==os.environ["G3_CI_DISPATCH_TOKEN"],"cross repository token required")
    (test_build if args.mode=="test_build" else publish_ci)(args)
