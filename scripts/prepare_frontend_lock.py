#!/usr/bin/env python3
"""Pin the latest build-relevant frontend release before any G3 firmware build."""
import argparse, base64, hashlib, io, json, os, time, urllib.error, urllib.parse, urllib.request, tarfile
from pathlib import PurePosixPath

FRONTEND="doa2011/iotcloud-community-frontend"
FIRMWARE="doa2011/iotcloud-community-firmware"
HEX=__import__("re").compile(r"^[0-9a-f]{40}$")
HASH=__import__("re").compile(r"^[0-9a-f]{64}$")
API="https://api.github.com"

def require(ok,msg):
    if not ok: raise ValueError(msg)

def token():
    value=os.environ.get("G3_CI_DISPATCH_TOKEN") or os.environ.get("GH_TOKEN")
    require(value,"G3_CI_DISPATCH_TOKEN is required for cross-repository frontend release/lock PR")
    return value

def request(path,method="GET",payload=None,binary=False):
    url=path if path.startswith("https://") else API+path
    headers={"User-Agent":"g3-ota-frontend-lock","Accept":"application/vnd.github+json","X-GitHub-Api-Version":"2022-11-28"}
    if not binary or path.startswith(API): headers["Authorization"]="Bearer "+token()
    if binary: headers["Accept"]="application/octet-stream"
    data=json.dumps(payload).encode() if payload is not None else None
    if data is not None: headers["Content-Type"]="application/json"
    req=urllib.request.Request(url,data=data,method=method,headers=headers)
    try:
        with urllib.request.urlopen(req,timeout=90) as response:
            raw=response.read(32*1024*1024+1)
            require(len(raw)<=32*1024*1024,"GitHub response too large")
            if response.status==204 or not raw: return None
            return raw if binary else json.loads(raw)
    except urllib.error.HTTPError as error:
        detail=error.read().decode("utf-8","replace")[:2000]
        raise RuntimeError(f"GitHub API {method} {url} -> HTTP {error.code}: {detail}") from None

def branch_head(repo,branch):
    item=request(f"/repos/{repo}/branches/{urllib.parse.quote(branch,safe='')}")
    sha=item["commit"]["sha"]
    require(HEX.fullmatch(sha),f"{repo}/{branch}: invalid commit")
    return sha

def build_relevant(path):
    p=PurePosixPath(path); name=p.name.lower()
    if path.startswith("docs/"): return False
    if p.parent==PurePosixPath(".") and (name.startswith("readme") or name.startswith("license") or name.startswith("contributing") or name in ("code_of_conduct.md","security.md")): return False
    return True

def changed_frontend_paths(locked_commit,current_commit):
    require(HEX.fullmatch(locked_commit) and HEX.fullmatch(current_commit),"invalid frontend commit")
    if locked_commit==current_commit: return []
    result=request(f"/repos/{FRONTEND}/compare/{locked_commit}...{current_commit}")
    require(result.get("status") in ("ahead","identical") and result.get("behind_by")==0,"frontend lock is not an ancestor of main; refusing an ambiguous comparison")
    if result.get("too_large"): return ["<comparison-too-large>"]
    files=result.get("files") or []
    require(result.get("ahead_by",0)==0 or bool(files),"frontend comparison returned no changed paths; refusing to assume no UI changes")
    if len(files) >= 300: return ["<comparison-truncated>"]
    return [path for item in files for path in (item["filename"],item.get("previous_filename")) if path]

def workflow_runs(sha):
    data=request(f"/repos/{FRONTEND}/actions/runs?branch=main&per_page=100")
    return [run for run in data.get("workflow_runs",[]) if run.get("head_sha")==sha and run.get("path","").split("@")[0]==".github/workflows/release.yml" and run.get("event") in ("push","workflow_dispatch")]

def get_release(sha):
    try: release=request(f"/repos/{FRONTEND}/releases/tags/frontend-{sha}")
    except RuntimeError as error:
        if "HTTP 404" in str(error): return None
        raise
    require(not release.get("draft") and release.get("tag_name")=="frontend-"+sha,"frontend release is draft or tag mismatch")
    return release

def wait_frontend_release(sha):
    runs=workflow_runs(sha)
    active=[r for r in runs if r.get("status") in ("queued","in_progress")]
    dispatched=False
    previous_ids={r["id"] for r in runs}
    if not active:
        latest=max(runs,key=lambda x:x.get("run_number",0),default=None)
        if latest and latest.get("status")=="completed" and latest.get("conclusion")=="success":
            for _ in range(6):
                release=get_release(sha)
                if release: return release
                time.sleep(10)
        request(f"/repos/{FRONTEND}/actions/workflows/release.yml/dispatches","POST",{"ref":"main"})
        dispatched=True
    deadline=time.monotonic()+7200
    last_state=None
    while time.monotonic()<deadline:
        release=get_release(sha)
        if release: return release
        require(branch_head(FRONTEND,"main")==sha,"frontend main moved during release; restart with its new exact commit")
        runs=workflow_runs(sha)
        if dispatched: runs=[r for r in runs if r["id"] not in previous_ids]
        active=[r for r in runs if r.get("status") in ("queued","in_progress")]
        if active:
            current=max(active,key=lambda x:x.get("run_number",0))
            state=(current["id"],current["status"])
            if state!=last_state:
                print(f"Frontend CI {current['html_url']} -> {current['status']}",flush=True)
                last_state=state
        else:
            latest=max(runs,key=lambda x:x.get("run_number",0),default=None)
            if latest and latest.get("status")=="completed" and latest.get("conclusion")!="success":
                if not dispatched:
                    request(f"/repos/{FRONTEND}/actions/workflows/release.yml/dispatches","POST",{"ref":"main"}); dispatched=True
                else: raise RuntimeError(f"Frontend CI failed: {latest.get('html_url')} ({latest.get('conclusion')})")
            elif latest and latest.get("status")=="completed" and latest.get("conclusion")=="success":
                raise RuntimeError(f"Frontend CI succeeded but immutable Release is missing: {latest.get('html_url')}")
            elif not latest and not dispatched:
                request(f"/repos/{FRONTEND}/actions/workflows/release.yml/dispatches","POST",{"ref":"main"}); dispatched=True
        time.sleep(15)
    raise TimeoutError("Timed out waiting for the exact frontend Release")

def verify_archive(archive,lock):
    with tarfile.open(fileobj=io.BytesIO(archive),mode="r:gz") as tar:
        members=tar.getmembers(); names=set()
        for member in members:
            p=PurePosixPath(member.name)
            require(not p.is_absolute() and ".." not in p.parts and "\\" not in member.name and str(p)==member.name and member.isfile(),"frontend archive contains unsafe path or non-file entry")
            require(member.name not in names,"frontend archive contains duplicate path")
            names.add(member.name)
        require("manifest.json" in names,"frontend archive manifest missing")
        manifest=json.load(tar.extractfile("manifest.json"))
        require(manifest.get("schema")==1 and manifest.get("repository")==lock["repository"] and manifest.get("commit")==lock["commit"],"frontend embedded manifest identity mismatch")
        files=manifest.get("files")
        require(isinstance(files,dict) and names==set(files)|{"manifest.json"},"frontend archive file list differs from embedded manifest")
        for member in members:
            if member.name=="manifest.json": continue
            digest=hashlib.sha256(tar.extractfile(member).read()).hexdigest()
            require(digest==files.get(member.name),f"frontend file SHA256 mismatch: {member.name}")

def release_lock(sha,allow_build=False):
    release=get_release(sha)
    if not release and allow_build:
        require(branch_head(FRONTEND,"main")==sha,"frontend main changed before dispatch")
        release=wait_frontend_release(sha)
    require(release is not None,"exact frontend Release missing; run source CI first")
    assets={a["name"]:a for a in release.get("assets",[])}
    require("frontend.lock.json" in assets and "frontend.tar.gz" in assets,"frontend Release lacks lock/archive assets")
    lock_asset=assets["frontend.lock.json"]; archive_asset=assets["frontend.tar.gz"]
    for item in (lock_asset,archive_asset):
        require(item["browser_download_url"]==f"https://github.com/{FRONTEND}/releases/download/frontend-{sha}/{item['name']}","unexpected frontend asset URL")
    lock_bytes=request(lock_asset["browser_download_url"],binary=True)
    archive=request(archive_asset["browser_download_url"],binary=True)
    if lock_asset.get("digest"): require(lock_asset["digest"]=="sha256:"+hashlib.sha256(lock_bytes).hexdigest(),"frontend lock Release asset digest mismatch")
    if archive_asset.get("digest"): require(archive_asset["digest"]=="sha256:"+hashlib.sha256(archive).hexdigest(),"frontend archive Release asset digest mismatch")
    lock=json.loads(lock_bytes)
    require(lock.get("schema")==1 and lock.get("repository")==FRONTEND and lock.get("commit")==sha and lock.get("release")=="frontend-"+sha and lock.get("asset")=="frontend.tar.gz" and HASH.fullmatch(lock.get("sha256","")),"frontend Release lock identity invalid")
    require(hashlib.sha256(archive).hexdigest()==lock["sha256"],"frontend archive SHA256 differs from Release lock")
    verify_archive(archive,lock)
    return lock

def read_firmware_lock(ref="main"):
    data=request(f"/repos/{FIRMWARE}/contents/frontend.lock.json?ref={urllib.parse.quote(ref,safe='')}")
    current=json.loads(base64.b64decode(data["content"]))
    require(current.get("schema")==1 and current.get("repository")==FRONTEND and HEX.fullmatch(current.get("commit","")) and HASH.fullmatch(current.get("sha256","")),"firmware frontend.lock.json is invalid")
    return current

def open_lock_pr(front_sha):
    prefix="hotfix/g3-frontend-lock-"+front_sha[:12]
    prs=request(f"/repos/{FIRMWARE}/pulls?state=open&per_page=100")
    for pr in prs:
        if (pr["head"]["ref"].startswith(prefix) and pr["base"]["ref"]=="main"
                and (pr["head"].get("repo") or {}).get("full_name")==FIRMWARE
                and read_firmware_lock(pr["head"]["sha"])["commit"]==front_sha): return pr["html_url"]
    return None

def create_lock_pr(lock):
    existing=open_lock_pr(lock["commit"])
    if existing: return existing
    main=request(f"/repos/{FIRMWARE}/git/ref/heads/main")["object"]["sha"]
    branch=f"hotfix/g3-frontend-lock-{lock['commit'][:12]}-{main[:7]}"
    parent=request(f"/repos/{FIRMWARE}/git/commits/{main}")
    lock_text=json.dumps(lock,indent=2)+"\n"
    blob=request(f"/repos/{FIRMWARE}/git/blobs","POST",{"content":lock_text,"encoding":"utf-8"})["sha"]
    tree=request(f"/repos/{FIRMWARE}/git/trees","POST",{"base_tree":parent["tree"]["sha"],"tree":[{"path":"frontend.lock.json","mode":"100644","type":"blob","sha":blob}]})["sha"]
    commit=request(f"/repos/{FIRMWARE}/git/commits","POST",{"message":f"build(g3): pin frontend {lock['commit'][:12]}","tree":tree,"parents":[main]})["sha"]
    request(f"/repos/{FIRMWARE}/git/refs","POST",{"ref":"refs/heads/"+branch,"sha":commit})
    pr=request(f"/repos/{FIRMWARE}/pulls","POST",{
        "title":"G3: update locked WebUI frontend","head":branch,"base":"main",
        "body":("Automated dependency update prepared by the G3 one-click publisher.\n\n"
                f"- Frontend commit: {lock['commit']}\n- Frontend archive SHA-256: {lock['sha256']}\n"
                f"- Immutable Release: https://github.com/{FRONTEND}/releases/tag/{lock['release']}\n\n"
                "ESP32 compilation waits until this lock PR is merged. Rerun the one-click publisher afterwards. "
                "MCU is not rebuilt for a frontend-only change.")
    })
    return pr["html_url"]

def write_outputs(values):
    output=os.environ.get("GITHUB_OUTPUT")
    if output:
        with open(output,"a",encoding="utf-8") as f:
            for key,value in values.items(): f.write(f"{key}={str(value).lower() if isinstance(value,bool) else value}\n")
    summary=os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary,"a",encoding="utf-8") as f:
            f.write("## Frontend lock check\n\n")
            f.write(f"- Frontend commit: {values['frontend_commit']}\n- Frontend archive SHA-256: {values['frontend_sha256']}\n")
            f.write(f"- Build-relevant frontend change: {values['source_changed']}\n- Firmware lock update required: {values['lock_changed']}\n")
            if values.get("lock_pr_url"): f.write(f"- Lock PR: {values['lock_pr_url']}\n")
            if values["lock_changed"]: f.write("\n**Firmware compilation is paused. Merge the lock PR, then rerun Publish G3 firmware.**\n")
            else: f.write("\nFrontend lock is current; firmware build may proceed.\n")

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--preflight",action="store_true",help="check and verify but do not create a lock PR")
    args=parser.parse_args()
    current=read_firmware_lock()
    frontend_sha=branch_head(FRONTEND,"main")
    paths=changed_frontend_paths(current["commit"],frontend_sha)
    source_changed=any(build_relevant(path) for path in paths)
    if args.preflight and source_changed and get_release(frontend_sha) is None:
        write_outputs({"frontend_commit":frontend_sha,"frontend_sha256":"","source_changed":True,"lock_changed":True,"lock_pr_url":""})
        print("Frontend Release missing; publish mode must build it first.")
        return 0
    target=release_lock(frontend_sha,allow_build=not args.preflight) if source_changed else release_lock(current["commit"])
    require(branch_head(FRONTEND,"main")==frontend_sha and read_firmware_lock()==current,"source moved; repeat lock check")
    if target["commit"]==current["commit"]: require(target==current,"immutable frontend Release differs from current lock")
    if not source_changed: print("No build-relevant frontend changes; preserving the current lock.",flush=True)
    changed=target!=current
    pr_url=create_lock_pr(target) if changed and not args.preflight else ""
    values={"frontend_commit":target["commit"],"frontend_sha256":target["sha256"],"source_changed":source_changed,"lock_changed":changed,"lock_pr_url":pr_url}
    write_outputs(values)
    print(json.dumps(values,indent=2))
    return 0

if __name__=="__main__":
    raise SystemExit(main())
