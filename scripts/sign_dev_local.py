#!/usr/bin/env python3
"""Locally sign only verified G3 dev exports. The private key stays on this host."""
import argparse, base64, hashlib, json, re, subprocess, tempfile, urllib.error
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from sync_dev import ESP,MCU,api,asset,choose,verified_binary,require
from g3_signing import PUBLIC_HEX,candidate_version,sign,verify

ROOT=Path(__file__).resolve().parents[1]
BRANCH="feature/g3-sense-hd-20261201"
def gh(*args):
    return subprocess.check_output(["gh",*args],text=True)
def lookup(repo,tag):
    try: return api(repo,"releases/tags/"+tag)
    except urllib.error.HTTPError as e:
        if e.code==404:return None
        raise
def approved_source(meta,branch):
    sha=meta["commit"]
    run=json.loads(gh("api",f"repos/{ESP}/actions/runs/{meta['run_id']}"))
    require(run["head_sha"]==sha and run["head_branch"]==branch and run["head_repository"]["full_name"]==ESP and run["event"]=="push" and run["path"].split("@")[0]==".github/workflows/build.yml" and run["conclusion"]=="success" and run["status"]=="completed","not an approved successful push build")
    arts=json.loads(gh("api",f"repos/{ESP}/actions/runs/{meta['run_id']}/artifacts"))["artifacts"]
    require(any(a["id"]==meta["artifact_id"] and a["name"]=="daikin-g3-firmware" and a.get("digest")==meta["artifact_digest"] for a in arts),"artifact identity not verified")
    src=json.loads(gh("api",f"repos/{ESP}/contents/common/ota/keyring.h?ref={sha}"))
    ring=base64.b64decode(src["content"]).decode()
    found=re.findall(r"\{\s*2\s*,\s*6\s*,\s*\{([^}]+)\}",ring)
    require(len(found)==1 and "".join(re.findall(r"0x([0-9a-fA-F]{2})",found[0])).lower()==PUBLIC_HEX,"target does not embed enrolled G3-only key 2")
    return run
def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--key",type=Path,required=True,help="Existing locally held G3 P-256 PEM")
    p.add_argument("--branch",default=BRANCH,help="Explicit approved development branch")
    p.add_argument("--check",action="store_true",help="Sign/verify locally without publishing")
    args=p.parse_args()
    keypath=args.key.expanduser().resolve()
    require(not keypath.is_relative_to(ROOT),"private key must be outside repository")
    pair=choose(api(ESP,"releases?per_page=30"),lambda sha:lookup(MCU,"g3-dev-mcu-"+sha))
    if not pair: print("No compatible candidate");return
    meta,release,mcu,mrelease=pair
    tag="g3-dev-signed-"+meta["commit"]
    existing=lookup(ESP,tag)
    image=verified_binary(ESP,release,meta);verified_binary(MCU,mrelease,mcu)
    if existing:
        require(existing["prerelease"] and not existing["draft"],"incomplete signed release requires review")
        blob=asset(ESP,existing,"daikin_BRY88BBA15G.ota.bin.signed",0x1e0000+192)
        verify(blob,commit=meta["commit"],image=image)
        print("Already signed and verified",tag);return
    run=approved_source(meta,args.branch)
    version=candidate_version(meta["version"],meta["commit"],run["run_number"])
    key=serialization.load_pem_private_key(keypath.read_bytes(),password=None)
    blob=sign(image,version,meta["commit"],key)
    info=verify(blob,commit=meta["commit"],image=image)
    print("Verified signed candidate",meta["version"],info["version"],hashlib.sha256(blob).hexdigest())
    if args.check:return
    with tempfile.TemporaryDirectory() as temp:
        path=Path(temp)/"daikin_BRY88BBA15G.ota.bin.signed";path.write_bytes(blob)
        subprocess.run(["gh","release","create",tag,str(path),"--repo",ESP,"--target",meta["commit"],"--draft","--prerelease","--title","G3 signed dev "+meta["version"],"--notes","G3-only key 2; verified CI candidate. Hardware validation pending."],check=True)
        subprocess.run(["gh","release","edit",tag,"--repo",ESP,"--draft=false","--prerelease","--latest=false"],check=True)
    print("Published",tag)
if __name__=="__main__":main()
