#!/usr/bin/env python3
"""Locally sign only verified G3 dev exports. The private key stays on this host."""
import argparse, base64, hashlib, json, os, re, subprocess, tempfile, urllib.error
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec
from sync_dev import ESP,MCU,api,asset,choose,exact_pair,verified_binary,require
from g3_signing import PUBLIC_HEX,candidate_version,sign,verify,raw_public

ROOT=Path(__file__).resolve().parents[1]
def load_private_key(path=None,env_name=None):
    require((path is not None) != bool(env_name),"specify exactly one private-key source")
    if env_name:
        pem=os.environ.get(env_name,"")
        require(bool(pem.strip()),"signing environment secret is empty or unavailable")
        key=serialization.load_pem_private_key(pem.encode("utf-8"),password=None)
    else:
        resolved=path.expanduser().resolve()
        require(not resolved.is_relative_to(ROOT),"private key must be outside repository")
        key=serialization.load_pem_private_key(resolved.read_bytes(),password=None)
    require(isinstance(key,ec.EllipticCurvePrivateKey) and isinstance(key.curve,ec.SECP256R1),"private key must be P-256")
    require(raw_public(key.public_key())==PUBLIC_HEX,"private key does not match enrolled G3 key 2")
    return key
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
    require(run["head_sha"]==sha and run["head_branch"]==branch and run["head_repository"]["full_name"]==ESP and run["event"] in ("push", "workflow_dispatch") and run["path"].split("@")[0]==".github/workflows/build.yml" and run["conclusion"]=="success" and run["status"]=="completed","not an approved successful source build")
    arts=json.loads(gh("api",f"repos/{ESP}/actions/runs/{meta['run_id']}/artifacts"))["artifacts"]
    require(any(a["id"]==meta["artifact_id"] and a["name"]=="daikin-g3-firmware" and a.get("digest")==meta["artifact_digest"] for a in arts),"artifact identity not verified")
    def source_file(path):
        obj=json.loads(gh("api",f"repos/{ESP}/contents/{path}?ref={sha}"))
        return base64.b64decode(obj["content"])
    require(json.loads(source_file("screen-source.lock.json"))==meta["screen_lock"] and json.loads(source_file("frontend.lock.json"))==meta["frontend_lock"],"source lock mismatch")
    ring=source_file("common/ota/keyring.h").decode()
    found=re.findall(r"\{\s*2\s*,\s*6\s*,\s*\{([^}]+)\}",ring)
    require(len(found)==1 and "".join(re.findall(r"0x([0-9a-fA-F]{2})",found[0])).lower()==PUBLIC_HEX,"target does not embed enrolled G3-only key 2")
    return run
def verify_ci_bytes(meta,image):
    # Do not trust a public Release's self-reported digest alone. Compare to
    # the exact authenticated Actions run and its independently produced bytes.
    with tempfile.TemporaryDirectory() as work:
        subprocess.run(["gh","run","download",str(meta["run_id"]),"--repo",ESP,"--name","daikin-g3-firmware","--dir",work],check=True)
        d=Path(work)
        require((d/meta["file"]).read_bytes()==image,"release differs from CI artifact")
        info=json.loads((d/"manifest-daikin-g3.json").read_text())
        require(info["hardware_model"]=="BRY88BBA15G" and info["firmware_variant"]=="full" and info["variants"]["auto"]["version"]["git_commit"]==meta["commit"] and info["variants"]["auto"]["version"]["version"]==meta["version"] and info["frontend"]["commit"]==meta["frontend_lock"]["commit"] and info["frontend"]["sha256"]==meta["frontend_lock"]["sha256"],"CI artifact manifest mismatch")

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("--key",type=Path,help="Local P-256 PEM file; keep outside the repository")
    p.add_argument("--key-env",help="Environment variable containing the PEM (for hosted CI secrets)")
    p.add_argument("--branch",default=BRANCH,help="Explicit approved development branch")
    p.add_argument("--check",action="store_true",help="Sign/verify without publishing")
    p.add_argument("--esp-commit",help="Exact ESP32 commit; requires --mcu-commit")
    p.add_argument("--mcu-commit",help="Exact locked MCU commit")
    args=p.parse_args()
    key=load_private_key(args.key,args.key_env)
    exact=bool(args.esp_commit or args.mcu_commit)
    require(not exact or bool(args.esp_commit and args.mcu_commit),"both exact commits required")
    pair=exact_pair(args.esp_commit,args.mcu_commit) if exact else choose(api(ESP,"releases?per_page=50"),api(MCU,"releases?per_page=50"))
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
    verify_ci_bytes(meta,image)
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
