#!/usr/bin/env python3
"""Dispatch only the peer G3 build required by an explicit cross-component change.

The coordinator never edits source locks. A joint MCU change is considered
declared only when the configured ESP32 dev branch already locks that MCU commit.
"""
import json
import os
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

from pair_policy import requires_peer
from sync_dev import ESP, MCU, api, metadata, require

DEFAULT_ESP_BRANCH = "feature/g3-sense-hd-20261201"
DEFAULT_MCU_BRANCH = "feature/htc-sense-hd-20261201"


def exports(repo, kind):
    releases = api(repo, "releases?per_page=50")
    result = []
    prefix = "g3-dev-" + kind + "-"
    for release in releases:
        if not release.get("tag_name", "").startswith(prefix):
            continue
        if release.get("draft") or not release.get("prerelease"):
            continue
        item = metadata(repo, kind, release)
        if item.get("manual_only"):
            continue
        result.append(item)
    return sorted(result, key=lambda item: item["run_id"], reverse=True)


def branch_heads(repo):
    branches = api(repo, "branches?per_page=100")
    return {item["name"]: item["commit"]["sha"] for item in branches}


def read_esp_lock(branch):
    ref = urllib.parse.quote(branch, safe="")
    item = api(ESP, "contents/screen-source.lock.json?ref=" + ref)
    import base64
    return json.loads(base64.b64decode(item["content"]).decode("utf-8"))["commit"]


def plan_actions(esp_meta, mcu_meta, mcu_release_commits,
                 esp_release_lock_commits, esp_branch_lock):
    """Pure decision function; used by unit tests and the live coordinator."""
    actions = []
    if esp_meta and requires_peer(esp_meta, "esp32"):
        target = esp_meta["screen_lock"]["commit"]
        if target not in mcu_release_commits:
            actions.append({"component": "mcu", "target_commit": target})

    if mcu_meta and requires_peer(mcu_meta, "mcu"):
        target = mcu_meta["commit"]
        # No source lock change means there is no declared joint release.
        if target == esp_branch_lock and target not in esp_release_lock_commits:
            actions.append({"component": "esp32", "target_commit": target})
    return actions


def recent_build_state(repo, workflow, branch, expected_sha):
    branch_q = urllib.parse.quote(branch, safe="")
    runs = api(repo, f"actions/workflows/{workflow}/runs?branch={branch_q}&per_page=30")
    matches = [run for run in runs.get("workflow_runs", [])
               if run.get("head_sha") == expected_sha
               and run.get("event") in ("push", "workflow_dispatch")]
    if not matches:
        return "not_started"
    latest = max(matches, key=lambda run: run.get("run_number", 0))
    if latest.get("status") in ("queued", "in_progress"):
        return "running"
    if latest.get("conclusion") == "success":
        return "successful_waiting_for_export"
    created = latest.get("created_at", "")
    try:
        when = datetime.fromisoformat(created.replace("Z", "+00:00"))
    except ValueError:
        return "recent_failure"
    if datetime.now(timezone.utc) - when < timedelta(minutes=30):
        return "recent_failure"
    return "retryable_failure"


def dispatch(repo, workflow, branch, expected_sha, inputs, token, dry_run):
    state = recent_build_state(repo, workflow, branch, expected_sha)
    if state != "not_started" and state != "retryable_failure":
        print(f"{repo}: {workflow} on {branch} ({expected_sha[:7]}) -> {state}; no duplicate dispatch")
        return state
    if dry_run:
        print(f"DRY RUN: dispatch {repo}/{workflow} ref={branch} inputs={inputs}")
        return "dry_run"
    if not token:
        raise RuntimeError(
            f"G3_CI_DISPATCH_TOKEN is missing; cannot dispatch required peer "
            f"build {repo}/{workflow} ref={branch}"
        )

    url = f"https://api.github.com/repos/{repo}/actions/workflows/{workflow}/dispatches"
    body = json.dumps({"ref": branch, "inputs": inputs or {}}).encode("utf-8")
    request = urllib.request.Request(
        url, data=body, method="POST",
        headers={
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "Content-Type": "application/json",
            "User-Agent": "g3-ota-pair-coordinator",
        },
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            require(response.status == 204, "unexpected workflow_dispatch response")
    except urllib.error.HTTPError as error:
        detail = error.read().decode("utf-8", "replace")
        raise RuntimeError(f"dispatch {repo}/{workflow} failed: HTTP {error.code}: {detail}") from None
    print(f"DISPATCHED {repo}/{workflow} ref={branch} expected={expected_sha}")
    return "dispatched"


def main():
    esp_branch = os.environ.get("G3_ESP32_BRANCH", DEFAULT_ESP_BRANCH)
    mcu_branch = os.environ.get("G3_MCU_BRANCH", DEFAULT_MCU_BRANCH)
    token = os.environ.get("G3_CI_DISPATCH_TOKEN", "")
    dry_run = os.environ.get("DRY_RUN", "false").lower() == "true"

    esp_items = exports(ESP, "esp32")
    mcu_items = exports(MCU, "mcu")
    esp_latest = esp_items[0] if esp_items else None
    mcu_latest = mcu_items[0] if mcu_items else None

    mcu_commits = {item["commit"] for item in mcu_items}
    esp_locks = {item["screen_lock"]["commit"] for item in esp_items}
    # A missing lock is not evidence that a cross-component change is independent.
    # Fail closed so a repository/branch/API problem cannot silently suppress a peer build.
    esp_branch_lock = read_esp_lock(esp_branch)

    actions = plan_actions(
        esp_latest, mcu_latest, mcu_commits, esp_locks, esp_branch_lock
    )
    if not actions:
        print("No peer build required; independent updates remain independently releasable.")
        return

    esp_heads = branch_heads(ESP)
    mcu_heads = branch_heads(MCU)
    for action in actions:
        if action["component"] == "mcu":
            target = action["target_commit"]
            branch = mcu_branch
            if mcu_heads.get(branch) != target:
                raise RuntimeError(
                    f"MCU peer build required for {target[:7]}, but configured export branch "
                    f"{branch} is not exactly at that commit; refusing to build a different revision."
                )
            dispatch(MCU, "test.yml", branch, target, {}, token, dry_run)
        else:
            target = action["target_commit"]
            actual = esp_heads.get(esp_branch)
            if actual is None:
                raise RuntimeError(f"Configured ESP32 branch does not exist: {esp_branch}")
            dispatch(ESP, "build.yml", esp_branch, actual, {"runner": "auto"}, token, dry_run)


if __name__ == "__main__":
    main()
