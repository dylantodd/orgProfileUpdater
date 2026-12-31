"""Refresh approved public profiles. The default and all manual previews are read-only."""

import argparse
from base64 import b64decode, b64encode
from collections import Counter
from dataclasses import dataclass
from datetime import datetime, timedelta
import hashlib
import json
import os
import re
import sys

import collector
from github_api import App, ApiError
import render
from simple import START, END

SHA = re.compile("[0-9a-f]{40}")
OWNER = re.compile(r"[a-zA-Z0-9](?:[a-zA-Z0-9-]{0,37}[a-zA-Z0-9])?")
COMMIT = """
mutation Refresh($input: CreateCommitOnBranchInput!) {
  createCommitOnBranch(input: $input) { commit { oid } }
}
"""


@dataclass(frozen=True)
class Target:
    org: str
    id: int
    layout: str = "standard"
    profile_id: int | None = None
    template: str | None = None
    minimum: int = 1
    enabled: bool = True
    require_all: bool = True

    def __post_init__(self):
        if not OWNER.fullmatch(self.org) or self.layout not in render.ASSETS:
            raise ValueError("Invalid owner or layout")
        for value in (self.id, self.minimum, self.profile_id if self.profile_id is not None else 1):
            if type(value) is not int or value < 1:
                raise ValueError("Invalid identifier or baseline")
        if type(self.enabled) is not bool or type(self.require_all) is not bool:
            raise ValueError("Invalid opt-in")
        if render.ASSETS[self.layout] and not SHA.fullmatch(self.template or ""):
            raise ValueError("Visual layouts require a pinned template")
        if self.layout != "standard" and self.profile_id is None:
            raise ValueError("Custom layouts require a profile ID")


def configure(raw):
    items = json.loads(raw)
    if not isinstance(items, list) or not items:
        raise ValueError("Expected a non-empty list")
    targets = [Target(**item) for item in items]
    if (len({t.org.lower() for t in targets}) != len(items)
            or len({t.id for t in targets}) != len(items)):
        raise ValueError("Repeated organization")
    return targets


def inventory(client, target):
    rows = list(client.pages("/installation/repositories", key="repositories"))
    ids = set()
    profile = None
    for item in rows:
        if (item["owner"]["id"] != target.id or item["id"] in ids
                or item["owner"]["login"].lower() != target.org.lower()):
            raise ValueError("Invalid owner or duplicate repository")
        ids.add(item["id"])
        if item["name"].lower() == ".github":
            if (profile or item["visibility"] != "public" or item["archived"]
                    or item["full_name"].lower() != target.org.lower() + "/.github"
                    or (target.profile_id and item["id"] != target.profile_id)):
                raise ValueError("Invalid profile destination")
            profile = item
    if target.profile_id and not profile:
        raise ValueError("Expected profile unavailable")
    return profile, rows


def snapshot(target, repos, cutoff):
    """Compact change hint. Never persist a project list, raw IDs or timestamps.

    The monthly reset and manual full scan bound the life of a stale hint.
    PR merges need a separate check, so event profiles always rescan.
    """
    if target.layout == "events":
        return None
    state = []
    for repo in repos:
        if repo["name"].lower() in {".github", ".github-private"}:
            continue
        if not repo.get("pushed_at") or not repo.get("updated_at"):
            return None
        state.append((repo["id"], repo["default_branch"], repo["pushed_at"],
                      repo["updated_at"], repo["visibility"]))
    data = [cutoff[:7], target.layout, target.template, target.minimum, target.require_all, sorted(state)]
    digest = hashlib.sha256(json.dumps(data).encode()).hexdigest()
    return "Profile-inventory-v1: " + digest


def profile_files(client, root, commit, paths):
    """Read fixed regular files by blob ID. Do not follow symlinks or LFS pointers."""
    listing = client.get(f"{root}/git/trees/{commit}", query={"recursive": "1"})
    if listing.get("truncated") is not False:
        raise ValueError("Incomplete profile tree")
    entries = {row["path"]: row for row in listing["tree"]}
    if "README.md" in paths and "profile/README.md" not in entries:
        return {}
    files = {}
    for path in paths:
        entry = entries["profile/" + path]
        if (entry["mode"] != "100644" or entry["type"] != "blob"
                or not SHA.fullmatch(entry["sha"]) or not 0 < entry["size"] <= render.MAX_BYTES):
            raise ValueError("Unexpected profile entry")
        blob = client.get(root + "/git/blobs/" + entry["sha"])
        if blob["encoding"] != "base64" or blob["sha"] != entry["sha"]:
            raise ValueError("Unexpected blob")
        raw = b64decode("".join(blob["content"].split()), validate=True)
        if len(raw) != entry["size"] or raw.startswith(b"version https://git-lfs."):
            raise ValueError("Incomplete profile file")
        files[path] = raw.decode("utf-8")
    return files


def publish(client, target, profile, parent, changes, cutoff, hint):
    """One conditional, atomic update. GitHub rejects a stale expectedHeadOid."""
    repo = target.org + "/.github"
    if (profile["full_name"].lower() != repo.lower() or profile["visibility"] != "public"
            or not SHA.fullmatch(parent) or "README.md" not in changes
            or set(changes) - {"README.md", *render.ASSETS[target.layout]}):
        raise ValueError("Unapproved destination")
    additions = [{"path": "profile/" + name, "contents": b64encode(value.encode()).decode()}
                 for name, value in changes.items()]
    message = {"headline": "Refresh profile activity through " + cutoff + " [skip ci]"}
    if hint:
        message["body"] = hint
    request = {
        "branch": {"repositoryNameWithOwner": repo, "branchName": profile["default_branch"]},
        "message": message,
        "expectedHeadOid": parent,
        "fileChanges": {"additions": additions},
    }
    result = client.request("POST", "/graphql", {"query": COMMIT, "variables": {"input": request}})
    if result.get("errors"):
        raise ValueError("Commit rejected or unconfirmed")
    head = result["data"]["createCommitOnBranch"]["commit"]["oid"]
    if not SHA.fullmatch(head) or head == parent:
        raise ValueError("Invalid commit receipt")
    actual = profile_files(client, "/repos/" + repo, head, changes)
    if actual != changes:
        raise ValueError("Verification failed")


def refresh(target, reader, writer, cutoff, *, scheduled=False):
    if not target.enabled:
        return "disabled"
    root = f"/repos/{target.org}/.github"
    with reader.access(target.org, target.id, pulls=target.layout == "events",
                       require_all=target.require_all) as client:
        profile, rows = inventory(client, target)
        if not profile:
            return "waiting"
        try:
            latest = client.get(root + "/commits",
                                query={"per_page": 1, "sha": profile["default_branch"]})
        except ApiError as exc:
            if exc.empty_repo and not target.profile_id:
                return "waiting"
            raise
        head = latest[0]["sha"]
        if not SHA.fullmatch(head):
            raise ValueError("Bad profile tip")
        hint = snapshot(target, rows, cutoff)
        if scheduled and hint and latest[0]["commit"]["message"].splitlines()[-1:] == [hint]:
            return "unchanged"
        assets = render.ASSETS[target.layout]
        live = profile_files(client, root, head, ("README.md", *assets))
        if not live:
            if target.profile_id:
                raise ValueError("Expected README missing")
            return "waiting"
        if target.layout == "standard" and all(x not in live["README.md"] for x in (START, END)):
            return "waiting"
        pending = set()
        try:
            stats = collector.collect(client, rows, target.layout, cutoff, pending=pending)
        except collector.NoHistory:
            if target.profile_id:
                raise
            return "waiting"
        if stats["repos"] < target.minimum:
            raise ValueError("Project coverage dropped")
        previous = render.STAMP.search(live["README.md"])
        reference = {}
        if assets and (not previous or previous[1] != render.signature(target.layout, stats)):
            reference = profile_files(client, root, target.template, assets)
        output = render.render(target.layout, live, stats, reference)
        changes = {key: val for key, val in output.items() if live[key] != val}
        if not changes:
            return "unchanged"
        if render.render(target.layout, output, stats, {}) != output:
            raise ValueError("Unstable rendering")
    if writer is None:
        return "would-change"
    with writer.access(target.org, target.id, write_repo=profile["id"]) as client:
        publish(client, target, profile, head, changes, cutoff, None if pending else hint)
    return "published"


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--publish", action="store_true", help="Allow changes after validation")
    parser.add_argument("--scheduled", action="store_true", help="Allow inventory fast path")
    args = parser.parse_args(argv)
    cutoff = (datetime.now(collector.CENTRAL).date() - timedelta(days=1)).isoformat()
    try:
        targets = configure(os.environ.pop("PROFILE_TARGETS"))
        reader = App.load("READER")
        writer = None
        if args.publish:
            if os.environ.get("PROFILES_ENABLED") != "true":
                raise ValueError("Publishing disabled")
            writer = App.load("WRITER")
    except Exception:
        print("Invalid configuration or missing credentials. No updates attempted.")
        return 1
    counts = Counter()
    for index, target in enumerate(targets, start=1):
        try:
            result = refresh(target, reader, writer, cutoff, scheduled=args.scheduled)
        except Exception as exc:
            # Public runner logs must not contain URLs, tokens, names, patches or raw errors.
            detail = f"HTTP {exc.status}" if isinstance(exc, ApiError) else "validation or access"
            print(f"Entry {index} could not be confirmed ({detail}). Check setup before retrying.")
            result = "blocked"
        counts[result] += 1
    print(f"Through {cutoff} CT. " + ", ".join(f"{k}={v}" for k, v in sorted(counts.items())))
    return int(bool(counts["blocked"]))


if __name__ == "__main__":
    sys.exit(main())
