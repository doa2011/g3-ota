#!/usr/bin/env python3
"""Verify the exact publicly served Dev manifest and both immutable files."""
import hashlib
import json
import os
import re
import time
import urllib.request
from urllib.parse import urljoin

BASE="https://doa2011.github.io/g3-ota/g3/dev/"

def get(path, limit):
    url=urljoin(BASE,path)
    if not url.startswith(BASE):
        raise ValueError("unexpected public URL")
    req=urllib.request.Request(url,headers={"Cache-Control":"no-cache","User-Agent":"G3-release-verifier"})
    with urllib.request.urlopen(req,timeout=45) as r:
        if not r.geturl().startswith(BASE):
            raise ValueError("unexpected redirect")
        data=r.read(limit+1)
    if len(data)>limit:
        raise ValueError("oversize asset")
    return data

def check():
    m=json.loads(get("manifest.json?verify="+str(time.time_ns()),65536))
    c=m["compatibility"]
    assert m["model"]=="BRY88BBA15G" and m["channel"]=="dev"
    assert str(m["build"])==os.environ["BUILD"]
    assert c["esp32_commit"]==os.environ["ESP_COMMIT"]
    assert c["mcu_commit"]==c["esp32_mcu_source_commit"]==os.environ["MCU_COMMIT"]
    assert c["frontend_commit"]==os.environ["FRONTEND_COMMIT"]
    assert c["frontend_sha256"]==os.environ["FRONTEND_SHA256"]
    assert m["components"]["esp32"]["format"]=="signed"
    for kind,limit in (("esp32",0x1e0000+192),("mcu",421888)):
        item=m["components"][kind]
        assert re.fullmatch(r"(?:build|signed)-[0-9]+/[A-Za-z0-9_.-]+",item["url"])
        assert 0<item["size"]<=limit
        if kind=="mcu": assert item["size"]==421888
        blob=get(item["url"]+"?verify="+str(time.time_ns()),limit)
        assert len(blob)==item["size"] and hashlib.sha256(blob).hexdigest()==item["sha256"]
        if kind=="esp32": assert blob.startswith(b"PHOTA001")
    return m

if __name__=="__main__":
    last=None
    for attempt in range(12):
        try:
            m=check()
            break
        except Exception as e:
            last=e
            print(f"Live check {attempt+1}/12: {e!r}",flush=True)
            time.sleep(15)
    else:
        raise RuntimeError("Pages deployed but exact live verification failed") from last
    c=m["compatibility"]
    text=(f"## Verified G3 Dev publication\n\n"
          f"- Frontend: {c['frontend_commit']} / SHA-256 {c['frontend_sha256']}\n"
          f"- MCU build: {'new CI' if os.environ.get('MCU_BUILT')=='true' else 'reused verified binary'}\n"
          f"- Build: {m['build']}\n"
          f"- ESP32: {m['components']['esp32']['version']} ([CI](https://github.com/doa2011/iotcloud-community-firmware/actions/runs/{os.environ['ESP_RUN']}))\n"
          f"- MCU: {m['components']['mcu']['version']} ([CI](https://github.com/doa2011/iotcloud-bry88bba15g-screenmcu/actions/runs/{os.environ['MCU_RUN']}))\n"
          f"- [Live manifest]({BASE}manifest.json)\n"
          "- Both online files match their manifest SHA-256.\n")
    print(text)
    if os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(os.environ["GITHUB_STEP_SUMMARY"],"a") as f: f.write(text)
