#!/usr/bin/env python3
"""Collect immutable G3 dev exports, pair exact MCU lock, persist atomically."""
import hashlib, json, re, sys, urllib.request, urllib.error
from pathlib import Path
from validate_catalog import validate_manifest
from g3_signing import verify as verify_signed

ESP="doa2011/iotcloud-community-firmware"
MCU="doa2011/iotcloud-bry88bba15g-screenmcu"
HEX=re.compile(r"^[0-9a-f]{40}$")
HASH=re.compile(r"^[0-9a-f]{64}$")
def require(ok,msg):
    if not ok: raise ValueError(msg)
def get(url,limit=4*1024*1024):
    require(url.startswith(("https://api.github.com/repos/","https://github.com/")),"unexpected source URL")
    req=urllib.request.Request(url,headers={"User-Agent":"g3-ota-catalog/1","Accept":"application/vnd.github+json" if "api.github.com" in url else "application/octet-stream"})
    with urllib.request.urlopen(req,timeout=45) as response:
        require(response.geturl().startswith("https://"),"insecure asset redirect")
        data=response.read(limit+1)
    require(len(data)<=limit,"oversized download")
    return data
def api(repo,path):
    return json.loads(get(f"https://api.github.com/repos/{repo}/{path}"))
def asset(repo,release,name,limit):
    tag=release["tag_name"]
    matches=[a for a in release["assets"] if a["name"]==name]
    require(len(matches)==1,"missing/duplicate "+name)
    a=matches[0]
    url=f"https://github.com/{repo}/releases/download/{tag}/{name}"
    require(a["browser_download_url"]==url and 0<a["size"]<=limit,"asset URL/size mismatch")
    data=get(url,limit)
    require(len(data)==a["size"],"asset size mismatch")
    if a.get("digest"):
        require(a["digest"]=="sha256:"+hashlib.sha256(data).hexdigest(),"release asset digest mismatch")
    return data
def metadata(repo,kind,release):
    tag=release["tag_name"]; prefix=f"g3-dev-{kind}-"
    sha=tag.removeprefix(prefix)
    require(tag.startswith(prefix) and HEX.fullmatch(sha) and release["prerelease"] and not release["draft"],"not approved dev export")
    m=json.loads(asset(repo,release,"g3-export.json",16384))
    expected="screen_firmware.bin" if kind=="mcu" else "daikin_BRY88BBA15G.ota.bin.raw"
    require(m["schema"]==1 and m["repository"]==repo and m["kind"]==kind and m["commit"]==sha and m["file"]==expected and HASH.fullmatch(m["sha256"]) and type(m["run_id"]) is int and m["run_id"]>0,"export identity mismatch")
    require(type(m["size"]) is int and (m["size"]==421888 if kind=="mcu" else 32<=m["size"]<=0x1e0000),"export size mismatch")
    require(m["version"].endswith("-"+sha[:6]),"embedded version does not match commit")
    return m
def choose(esp_releases,mcu_lookup,load=metadata):
    candidates=[]
    for release in esp_releases:
        if not release["tag_name"].startswith("g3-dev-esp32-") or release["draft"] or not release["prerelease"]: continue
        esp=load(ESP,"esp32",release)
        lock=esp["screen_lock"]
        require(lock["repository"]==MCU and HEX.fullmatch(lock["commit"]),"invalid paired lock")
        candidates.append((esp["run_id"],esp,release))
    for _,esp,release in sorted(candidates,key=lambda x:x[0],reverse=True):
        mrel=mcu_lookup(esp["screen_lock"]["commit"])
        if mrel is None: continue
        mcu=load(MCU,"mcu",mrel)
        require(mcu["commit"]==esp["screen_lock"]["commit"],"MCU lock mismatch")
        return esp,release,mcu,mrel
    return None
def verified_binary(repo,release,m):
    data=asset(repo,release,m["file"],m["size"])
    require(len(data)==m["size"] and hashlib.sha256(data).hexdigest()==m["sha256"],"firmware integrity mismatch")
    info=json.loads(asset(repo,release,"manifest.json" if m["kind"]=="mcu" else "manifest-daikin-g3.json",2*1024*1024))
    if m["kind"]=="mcu":
        require(info["source"]["commit"]==m["commit"] and info["source"]["version"]==m["version"] and info["sha256"]==m["sha256"] and info["installable"] and not info["recovery_only"],"MCU manifest mismatch")
    else:
        ver=info["variants"]["auto"]["version"]
        require(info["hardware_model"]=="BRY88BBA15G" and ver["git_commit"]==m["commit"] and ver["version"]==m["version"] and info["frontend"]["commit"]==m["frontend_lock"]["commit"] and info["frontend"]["sha256"]==m["frontend_lock"]["sha256"] and data[0]==0xe9,"ESP manifest mismatch")
    return data
def main(root):
    channel=root/"g3"/"dev"
    manifest=channel/"manifest.json"
    old=json.loads(manifest.read_text()) if manifest.exists() else None
    def lookup(sha):
        try: return api(MCU,"releases/tags/g3-dev-mcu-"+sha)
        except urllib.error.HTTPError as e:
            if e.code==404: return None
            raise
    pair=choose(api(ESP,"releases?per_page=30"),lookup)
    if not pair: print("No compatible pair exported yet; retaining catalog");return
    esp,er,mcu,mr=pair
    build=esp["run_id"]
    if old and old["build"]>build:
        validate_manifest(manifest); print("Newer catalog retained");return
    tag="g3-dev-signed-"+esp["commit"]
    try: sr=api(ESP,"releases/tags/"+tag)
    except urllib.error.HTTPError as e:
        if e.code!=404:raise
        sr=None
    old_signed=bool(old and old["components"]["esp32"].get("format")=="signed")
    if old and old["build"]==build and (old_signed or sr is None):
        validate_manifest(manifest);print("Already published");return
    if old_signed and sr is None:
        validate_manifest(manifest);print("Retaining last signed candidate until new signing completes");return
    folder=channel/f"build-{build}"
    binaries=[(esp,verified_binary(ESP,er,esp)),(mcu,verified_binary(MCU,mr,mcu))]
    # A raw build can be upgraded to signed without changing existing files.
    signed=None
    if sr is not None:
        require(sr["tag_name"]==tag and sr["prerelease"] and not sr["draft"],"invalid signed release")
        signed=asset(ESP,sr,"daikin_BRY88BBA15G.ota.bin.signed",0x1e0000+192)
        verify_signed(signed,commit=esp["commit"],image=binaries[0][1])
    folder.mkdir(parents=True,exist_ok=True)
    components={}
    def immutable(path,data):
        if path.exists():require(path.read_bytes()==data,"immutable asset differs")
        else:path.write_bytes(data)
    for meta,data in binaries:
        immutable(folder/meta["file"],data)
        item={k:meta[k] for k in ("version","size","sha256")}
        item["url"]=f"build-{build}/"+meta["file"]
        if meta["kind"]=="esp32": item["format"]="raw"
        components[meta["kind"]]=item
    immutable(folder/"provenance.json",(json.dumps({"esp32":esp,"mcu":mcu},indent=2)+"\n").encode())
    if signed is not None:
        name="daikin_BRY88BBA15G.ota.bin.signed"
        signed_folder=channel/f"signed-{build}";signed_folder.mkdir(exist_ok=True)
        immutable(signed_folder/name,signed)
        components["esp32"]={"version":esp["version"],"size":len(signed),"sha256":hashlib.sha256(signed).hexdigest(),"url":f"signed-{build}/"+name,"format":"signed"}
    result={"schema":1,"model":"BRY88BBA15G","channel":"dev","build":build,"components":components,
        "compatibility":{"esp32_commit":esp["commit"],"mcu_commit":mcu["commit"],"frontend_commit":esp["frontend_lock"]["commit"]},
        "changelog":["CI-verified paired dev candidate; hardware validation pending.",("ESP32 online install: G3 key 2 signature verified." if signed is not None else "ESP32 raw is download-only. Online ESP32 installation requires trusted signature."),"MCU resource update is separate from Sense pack; generate the pack locally."]}
    # Validate temporary manifest in the same directory before publishing it.
    temp=channel/".manifest.new"
    temp.write_text(json.dumps(result,indent=2)+"\n")
    validate_manifest(temp); temp.replace(manifest)
    print("Published dev pair",build,esp["version"],mcu["version"])
if __name__=="__main__":
    main(Path(sys.argv[1] if len(sys.argv)>1 else "site"))
