"""Add an explicitly authorized immutable Sense pack to the compatible Dev catalog."""
import json,re,sys
from pathlib import Path
from sense_pack import validate_pack,require
from validate_catalog import validate_manifest
def main(root):
    channel=root/"g3"/"dev"; descriptor=channel/"sense-release.json"; manifest=channel/"manifest.json"
    if not descriptor.exists():
        print("No approved public Sense pack; personal mobile converter remains available");return
    require(manifest.is_file(),"Sense requires an existing paired firmware catalog")
    d=json.loads(descriptor.read_text());m=json.loads(manifest.read_text())
    require(d.get("schema")==1 and isinstance(d.get("redistribution_evidence"),str) and d["redistribution_evidence"].strip(),"explicit redistribution evidence required")
    require(isinstance(d.get("sha256"),str) and re.fullmatch("[a-f0-9]{64}",d["sha256"]) and isinstance(d.get("version"),str) and re.fullmatch("[A-Za-z0-9._+-]{1,64}",d["version"]),"invalid Sense release identity")
    if d.get("mcu_commit")!=m.get("compatibility",{}).get("mcu_commit"):
        print("Sense approval is for a different MCU; no publication");return
    url="sense-"+d["sha256"]+"/sense.pack";p=channel/url
    require(p.is_file() and not p.is_symlink(),"missing approved Sense asset")
    info=validate_pack(p.read_bytes());require(info["sha256"]==d["sha256"],"approved Sense hash mismatch")
    m["components"]["sense"]={"version":d["version"],"size":info["size"],"sha256":info["sha256"],"url":url}
    msg="Sense HD resource pack: validated and approved for redistribution."
    m["changelog"]=[x for x in m.get("changelog",[]) if not x.startswith("MCU resource update is separate") and x!=msg][:19]+[msg]
    temp=channel/".sense-manifest.new";temp.write_text(json.dumps(m,indent=2)+"\n");validate_manifest(temp);temp.replace(manifest)
    print("Approved Sense published",info)
if __name__=="__main__":main(Path(sys.argv[1] if len(sys.argv)>1 else "site"))
