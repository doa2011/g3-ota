#!/usr/bin/env python3
"""Collect immutable G3 dev exports and publish independent or exact joint pairs."""
import hashlib
import json
import os
import re
import sys
import urllib.request
import urllib.error
from pathlib import Path

from validate_catalog import validate_manifest
from g3_signing import verify as verify_signed
from pair_policy import pair_is_joint, safe_pair_is_compatible

ESP = "doa2011/iotcloud-community-firmware"
MCU = "doa2011/iotcloud-bry88bba15g-screenmcu"
HEX = re.compile(r"^[0-9a-f]{40}$")
HASH = re.compile(r"^[0-9a-f]{64}$")


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def get(url, limit=4 * 1024 * 1024):
    require(url.startswith(("https://api.github.com/repos/", "https://github.com/")),
            "unexpected source URL")
    headers = {
        "User-Agent": "g3-ota-catalog/1",
        "Accept": "application/vnd.github+json" if "api.github.com" in url
        else "application/octet-stream",
    }
    token = (os.environ.get("G3_CI_DISPATCH_TOKEN", "")
             or os.environ.get("GH_TOKEN", "")
             or os.environ.get("GITHUB_TOKEN", ""))
    if "api.github.com" in url and token:
        headers["Authorization"] = "Bearer " + token
    req = urllib.request.Request(url, headers=headers)
    with urllib.request.urlopen(req, timeout=45) as response:
        require(response.geturl().startswith("https://"), "insecure asset redirect")
        data = response.read(limit + 1)
    require(len(data) <= limit, "oversized download")
    return data


def api(repo, path):
    return json.loads(get(f"https://api.github.com/repos/{repo}/{path}"))


def asset(repo, release, name, limit):
    tag = release["tag_name"]
    matches = [a for a in release["assets"] if a["name"] == name]
    require(len(matches) == 1, "missing/duplicate " + name)
    item = matches[0]
    url = f"https://github.com/{repo}/releases/download/{tag}/{name}"
    require(item["browser_download_url"] == url and 0 < item["size"] <= limit,
            "asset URL/size mismatch")
    data = get(url, limit)
    require(len(data) == item["size"], "asset size mismatch")
    if item.get("digest"):
        require(item["digest"] == "sha256:" + hashlib.sha256(data).hexdigest(),
                "release asset digest mismatch")
    return data


def metadata(repo, kind, release):
    tag = release["tag_name"]
    prefix = f"g3-dev-{kind}-"
    sha = tag.removeprefix(prefix)
    require(tag.startswith(prefix) and HEX.fullmatch(sha)
            and release["prerelease"] and not release["draft"],
            "not approved dev export")
    meta = json.loads(asset(repo, release, "g3-export.json", 16384))
    expected = "screen_firmware.bin" if kind == "mcu" else "daikin_BRY88BBA15G.ota.bin.raw"
    require(meta["schema"] == 1 and meta["repository"] == repo
            and meta["kind"] == kind and meta["commit"] == sha
            and meta["file"] == expected and HASH.fullmatch(meta["sha256"])
            and type(meta["run_id"]) is int and meta["run_id"] > 0,
            "export identity mismatch")
    require(type(meta["size"]) is int
            and (meta["size"] == 421888 if kind == "mcu"
                 else 32 <= meta["size"] <= 0x1e0000),
            "export size mismatch")
    require(meta["version"].endswith("-" + sha[:6]),
            "embedded version does not match commit")
    if "changed_paths" in meta:
        require(isinstance(meta["changed_paths"], list)
                and all(isinstance(path, str) and path for path in meta["changed_paths"]),
                "invalid changed_paths impact metadata")
    if "impact_unknown" in meta:
        require(type(meta["impact_unknown"]) is bool, "invalid impact_unknown metadata")
    if "manual_only" in meta:
        require(type(meta["manual_only"]) is bool, "invalid manual-only metadata")
    return meta


def eligible_automatic(meta, kind, trusted_pair=None):
    """Unpublished manual exports cannot be collected by scheduled Pages."""
    return not meta.get("manual_only", False) or (
        (trusted_pair or {}).get(kind + "_commit") == meta.get("commit")
    )


def choose(esp_releases, mcu_releases, load=metadata, trusted_pair=None):
    """Choose the newest safe pair.

    Independent changes may be published as one manifest update without
    rebuilding the peer. If either side changes a cross-component contract,
    the ESP32 lock must exactly identify the MCU binary commit.
    """
    esp_candidates = []
    for release in esp_releases:
        if (not release.get("tag_name", "").startswith("g3-dev-esp32-")
                or release.get("draft") or not release.get("prerelease")):
            continue
        esp = load(ESP, "esp32", release)
        if not eligible_automatic(esp, "esp32", trusted_pair):
            continue
        lock = esp.get("screen_lock")
        require(isinstance(lock, dict) and lock.get("repository") == MCU
                and isinstance(lock.get("commit"), str)
                and HEX.fullmatch(lock["commit"]), "invalid paired lock")
        esp_candidates.append((esp, release))

    mcu_candidates = []
    for release in mcu_releases:
        if (not release.get("tag_name", "").startswith("g3-dev-mcu-")
                or release.get("draft") or not release.get("prerelease")):
            continue
        mcu = load(MCU, "mcu", release)
        if not eligible_automatic(mcu, "mcu", trusted_pair):
            continue
        mcu_candidates.append((mcu, release))

    pairs = []
    for esp, esp_release in esp_candidates:
        for mcu, mcu_release in mcu_candidates:
            if not safe_pair_is_compatible(esp, mcu, trusted_pair):
                continue
            score = (
                max(esp["run_id"], mcu["run_id"]),
                esp["run_id"] + mcu["run_id"],
                min(esp["run_id"], mcu["run_id"]),
            )
            pairs.append((score, esp, esp_release, mcu, mcu_release))
    if not pairs:
        return None
    _, esp, esp_release, mcu, mcu_release = max(pairs, key=lambda item: item[0])
    return esp, esp_release, mcu, mcu_release


def exact_pair(esp_sha, mcu_sha):
    """Select only the requested immutable pair, never the newest candidate."""
    require(HEX.fullmatch(esp_sha) and HEX.fullmatch(mcu_sha), "full source commits required")
    er = api(ESP, "releases/tags/g3-dev-esp32-" + esp_sha)
    mr = api(MCU, "releases/tags/g3-dev-mcu-" + mcu_sha)
    e, m = metadata(ESP, "esp32", er), metadata(MCU, "mcu", mr)
    lock = e.get("screen_lock") or {}
    require(lock.get("repository") == MCU and lock.get("commit") == mcu_sha,
            "requested MCU does not match exact ESP32 source lock")
    return e, er, m, mr


def verified_binary(repo, release, meta):
    data = asset(repo, release, meta["file"], meta["size"])
    require(len(data) == meta["size"]
            and hashlib.sha256(data).hexdigest() == meta["sha256"],
            "firmware integrity mismatch")
    manifest_name = "manifest.json" if meta["kind"] == "mcu" else "manifest-daikin-g3.json"
    info = json.loads(asset(repo, release, manifest_name, 2 * 1024 * 1024))
    if meta["kind"] == "mcu":
        require(info["source"]["commit"] == meta["commit"]
                and info["source"]["version"] == meta["version"]
                and info["sha256"] == meta["sha256"]
                and info["installable"] and not info["recovery_only"],
                "MCU manifest mismatch")
    else:
        version = info["variants"]["auto"]["version"]
        require(info["hardware_model"] == "BRY88BBA15G"
                and version["git_commit"] == meta["commit"]
                and version["version"] == meta["version"]
                and info["frontend"]["commit"] == meta["frontend_lock"]["commit"]
                and info["frontend"]["sha256"] == meta["frontend_lock"]["sha256"]
                and data[0] == 0xE9, "ESP manifest mismatch")
    return data


def main(root, expected_esp=None, expected_mcu=None):
    channel = root / "g3" / "dev"
    manifest = channel / "manifest.json"
    old = json.loads(manifest.read_text()) if manifest.exists() else None
    old_compat = old.get("compatibility", {}) if old else {}
    exact = bool(expected_esp or expected_mcu)
    require(not exact or bool(expected_esp and expected_mcu), "both exact commits required")
    pair = exact_pair(expected_esp, expected_mcu) if exact else choose(
        api(ESP, "releases?per_page=50"), api(MCU, "releases?per_page=50"), trusted_pair=old_compat)
    if not pair:
        print("No compatible candidate pair; retaining the current catalog")
        return

    esp, esp_release, mcu, mcu_release = pair
    joint = exact or pair_is_joint(esp, mcu, old_compat)
    same_pair = bool(
        old
        and old_compat.get("esp32_commit") == esp["commit"]
        and old_compat.get("mcu_commit") == mcu["commit"]
    )
    build = old["build"] if same_pair else max(
        esp["run_id"], mcu["run_id"], (old["build"] + 1) if old else 1
    )

    signed_tag = "g3-dev-signed-" + esp["commit"]
    try:
        signed_release = api(ESP, "releases/tags/" + signed_tag)
    except urllib.error.HTTPError as error:
        if error.code != 404:
            raise
        signed_release = None

    old_esp_component = (old or {}).get("components", {}).get("esp32", {})
    old_signed = old_esp_component.get("format") == "signed"
    old_esp_commit = old_compat.get("esp32_commit")

    if exact:
        require(signed_release is not None, "exact manual release requires a signed ESP32 release")
    if same_pair and (old_signed or signed_release is None):
        validate_manifest(manifest)
        if exact:
            require(old_compat.get("frontend_commit")==esp["frontend_lock"]["commit"],"existing frontend commit mismatch")
            digest=esp["frontend_lock"]["sha256"]
            require(old_compat.get("frontend_sha256",digest)==digest,"existing frontend SHA256 mismatch")
            if "frontend_sha256" not in old_compat:
                old_compat["frontend_sha256"]=digest
                temp=channel/".manifest.new"
                temp.write_text(json.dumps(old,indent=2)+"\n")
                validate_manifest(temp)
                temp.replace(manifest)
        print("Already published", build)
        return
    if old_signed and signed_release is None and old_esp_commit != esp["commit"]:
        validate_manifest(manifest)
        print("Retaining last signed catalog until the new ESP32 signature is ready")
        return

    esp_binary = verified_binary(ESP, esp_release, esp)
    mcu_binary = verified_binary(MCU, mcu_release, mcu)
    signed = None
    if signed_release is not None:
        require(signed_release["tag_name"] == signed_tag
                and signed_release["prerelease"] and not signed_release["draft"],
                "invalid signed release")
        signed = asset(ESP, signed_release, "daikin_BRY88BBA15G.ota.bin.signed",
                       0x1E0000 + 192)
        verify_signed(signed, commit=esp["commit"], image=esp_binary)
    elif old_signed and old_esp_commit == esp["commit"]:
        old_url = old_esp_component["url"]
        old_path = (channel / old_url).resolve()
        require(old_path.is_relative_to(channel.resolve()) and old_path.is_file(),
                "previous signed ESP32 asset is unavailable")
        signed = old_path.read_bytes()
        verify_signed(signed, commit=esp["commit"], image=esp_binary)

    folder = channel / f"build-{build}"
    folder.mkdir(parents=True, exist_ok=True)

    def immutable(path, data):
        if path.exists():
            require(path.read_bytes() == data, "immutable asset differs")
        else:
            path.write_bytes(data)

    binaries = ((esp, esp_binary), (mcu, mcu_binary))
    components = {}
    for meta, data in binaries:
        immutable(folder / meta["file"], data)
        item = {key: meta[key] for key in ("version", "size", "sha256")}
        item["url"] = f"build-{build}/" + meta["file"]
        if meta["kind"] == "esp32":
            item["format"] = "raw"
        components[meta["kind"]] = item

    provenance = {
        "release_mode": "joint" if joint else "independent",
        "esp32": esp,
        "mcu": mcu,
    }
    immutable(folder / "provenance.json",
              (json.dumps(provenance, indent=2) + "\n").encode())

    if signed is not None:
        name = "daikin_BRY88BBA15G.ota.bin.signed"
        signed_folder = channel / f"signed-{build}"
        signed_folder.mkdir(parents=True, exist_ok=True)
        immutable(signed_folder / name, signed)
        components["esp32"] = {
            "version": esp["version"],
            "size": len(signed),
            "sha256": hashlib.sha256(signed).hexdigest(),
            "url": f"signed-{build}/" + name,
            "format": "signed",
        }

    result = {
        "schema": 1,
        "model": "BRY88BBA15G",
        "channel": "dev",
        "build": build,
        "components": components,
        "compatibility": {
            "esp32_commit": esp["commit"],
            "mcu_commit": mcu["commit"],
            "esp32_mcu_source_commit": esp["screen_lock"]["commit"],
            "frontend_commit": esp["frontend_lock"]["commit"],
            "frontend_sha256": esp["frontend_lock"]["sha256"],
            "joint_required": joint,
        },
        "changelog": [
            ("CI-verified joint release; both components satisfy the exact MCU source lock."
             if joint else
             "CI-verified independent update; no cross-component contract changed."),
            ("ESP32 online install: G3 key 2 signature verified."
             if signed is not None else
             "ESP32 raw is download-only. Online ESP32 installation requires trusted signature."),
            "MCU and ESP32 artifacts are immutable; the manifest is published last.",
        ],
    }

    temp = channel / ".manifest.new"
    temp.write_text(json.dumps(result, indent=2) + "\n")
    validate_manifest(temp)
    temp.replace(manifest)
    print(
        "Published G3", "joint pair" if joint else "independent component update",
        build, esp["version"], mcu["version"],
    )


if __name__ == "__main__":
    import argparse
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("root", nargs="?", default="site", type=Path)
    p.add_argument("--esp-commit")
    p.add_argument("--mcu-commit")
    args = p.parse_args()
    main(args.root, args.esp_commit, args.mcu_commit)
