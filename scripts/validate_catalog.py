#!/usr/bin/env python3
"""Validate G3 OTA manifests and every immutable asset before Pages deployment."""
import hashlib
import json
import re
import struct
import sys
from pathlib import Path, PurePosixPath

LIMITS = {"esp32": 0x1E0000 + 192, "mcu": 421888, "sense": 0x100000, "font": 0x1FE000}
VERSION = re.compile(r"^[A-Za-z0-9._+-]{1,64}$")
HASH = re.compile(r"^[a-f0-9]{64}$")
ASSET = re.compile(r"^[A-Za-z0-9_.-]+(?:/[A-Za-z0-9_.-]+)*$")

def fail(message):
    raise ValueError(message)

def validate_manifest(path: Path):
    channel = path.parent.name
    if channel not in ("stable", "beta", "dev"):
        fail(f"{path}: unknown channel directory")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("schema") != 1 or data.get("model") != "BRY88BBA15G" or data.get("channel") != channel:
        fail(f"{path}: wrong schema, model, or channel")
    if type(data.get("build")) is not int or data["build"] < 1:
        fail(f"{path}: build must be a positive integer")
    components = data.get("components")
    if not isinstance(components, dict) or not components:
        fail(f"{path}: components must be a non-empty object")
    for kind, item in components.items():
        if kind not in LIMITS or not isinstance(item, dict):
            fail(f"{path}: unsupported component {kind!r}")
        version, size, digest, url = (item.get(k) for k in ("version", "size", "sha256", "url"))
        if not isinstance(version, str) or not VERSION.fullmatch(version):
            fail(f"{path}: invalid {kind} version")
        if type(size) is not int or not 32 <= size <= LIMITS[kind]:
            fail(f"{path}: invalid {kind} size")
        if kind == "mcu" and size != LIMITS["mcu"]:
            fail(f"{path}: MCU image must be exactly {LIMITS['mcu']} bytes")
        if not isinstance(digest, str) or not HASH.fullmatch(digest):
            fail(f"{path}: invalid {kind} SHA256")
        if not isinstance(url, str) or not ASSET.fullmatch(url):
            fail(f"{path}: unsafe {kind} asset URL")
        parts = PurePosixPath(url).parts
        if any(p in (".", "..") for p in parts):
            fail(f"{path}: traversal in {kind} URL")
        asset = path.parent.joinpath(*parts)
        if not asset.is_file() or asset.is_symlink():
            fail(f"{path}: missing or symlink asset {url}")
        if asset.stat().st_size != size:
            fail(f"{path}: {kind} size mismatch")
        if hashlib.sha256(asset.read_bytes()).hexdigest() != digest:
            fail(f"{path}: {kind} SHA256 mismatch")
        if kind == "esp32":
            # Dev raw candidate is downloadable only; WebUI deliberately
            # offers install exclusively for format=signed. Stable/beta
            # require signed envelopes as before.
            if item.get("format") == "raw":
                if channel != "dev" or not url.endswith(".ota.bin.raw") or size > 0x1E0000:
                    fail(f"{path}: raw ESP32 is dev download-only")
                if asset.read_bytes()[0] != 0xE9:
                    fail(f"{path}: invalid ESP32 raw image magic")
                continue
            if item.get("format") != "signed" or not url.endswith(".signed"):
                fail(f"{path}: only signed ESP32 packages may be published for online install")
            blob = asset.read_bytes()
            if len(blob) < 192:
                fail(f"{path}: truncated signed ESP32 package")
            magic, fmt, header_size, key_id, model_id, hardware, image_len, counter = struct.unpack_from("<8sHHIHHIQ", blob)
            if (magic != b"PHOTA001" or fmt != 1 or header_size != 128 or model_id != 6 or hardware != 1 or image_len != len(blob)-192):
                fail(f"{path}: invalid ESP32 signed package envelope")
            if blob[116] not in (1, 2) or any(blob[117:128]):
                fail(f"{path}: invalid ESP32 signed package channel/reserved bytes")
            if hashlib.sha256(blob[192:]).digest() != blob[32:64]:
                fail(f"{path}: signed package payload digest mismatch")
            if key_id < 1:
                fail(f"{path}: invalid signing key id")
            if channel == "dev":
                from g3_signing import verify
                commit=data.get("compatibility",{}).get("esp32_commit")
                if not isinstance(commit,str) or not re.fullmatch("[a-f0-9]{40}",commit) or not version.endswith("-"+commit[:6]):
                    fail(f"{path}: missing signed dev build identity")
                verify(blob,commit=commit)
        elif kind == "mcu" and not url.endswith(".bin"):
            fail(f"{path}: MCU image must be a .bin file")
        elif kind == "sense":
            from sense_pack import validate_pack
            if not url.endswith(".pack"):
                fail(f"{path}: invalid Sense asset suffix")
            validate_pack(asset.read_bytes())
    return data

def main():
    root = Path(sys.argv[1] if len(sys.argv) > 1 else "site").resolve()
    manifests = sorted(root.glob("g3/*/manifest.json"))
    for manifest in manifests:
        data = validate_manifest(manifest)
        print(f"OK {manifest.relative_to(root)} build={data['build']} components={','.join(data['components'])}")
    print(f"Validated {len(manifests)} G3 catalog(s); no placeholder manifests are published.")

if __name__ == "__main__":
    try:
        main()
    except (ValueError, OSError, json.JSONDecodeError) as error:
        print(f"ERROR: {error}", file=sys.stderr)
        raise SystemExit(1)
