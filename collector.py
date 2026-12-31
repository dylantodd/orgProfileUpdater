"""Summarize default-branch activity. Only aggregate values leave the collector."""

from datetime import date, datetime
import re
from zoneinfo import ZoneInfo

from github_api import ApiError


CENTRAL = ZoneInfo("America/Chicago")
PAGE = 100
SHA = re.compile(r"[0-9a-f]{40}")
EXTENSIONS = {
    "JavaScript": "js jsx mjs cjs", "TypeScript": "ts tsx", "Swift": "swift",
    "Python": "py", "CSS": "css", "HTML": "html htm", "SQL": "sql",
    "Shell": "sh bash zsh", "PHP": "php", "Go": "go", "R": "r", "Kotlin": "kt",
    "Rust": "rs", "Ruby": "rb", "SCSS": "scss", "Less": "less", "Vue": "vue",
    "Java": "java", "C": "c", "C++": "cpp", "C#": "cs", "Lua": "lua", "Dart": "dart",
}
LANGUAGES = {ext: name for name, exts in EXTENSIONS.items() for ext in exts.split()}
EXCLUDE = re.compile(
    r"(^|/)(\.git|\.venv|venv|vendors?|third[-_]party|node_modules|bower_components|"
    r"pods|carthage|\.build|\.next|__pycache__|coverage|deriveddata|site-packages|"
    r"\.cache)(/|$)|\.(min|bundle|generated)\.[^.]+$"
)


class NoHistory(ValueError):
    """No project had any commits by the end of the reporting period."""


def _day(timestamp):
    try:
        instant = datetime.fromisoformat(timestamp)
        if instant.tzinfo is None:
            raise ValueError
        return instant.astimezone(CENTRAL).date().isoformat()
    except (ValueError, TypeError, OverflowError):
        raise ValueError("Invalid activity timestamp") from None


def _history(api, path, branch, cutoff, pending):
    """Read the first page by branch name, then pin to its tip across pushes."""
    local = set()
    page = 1
    ref = branch
    while True:
        try:
            rows = api.get(path + "/commits", query={"sha": ref, "page": page, "per_page": PAGE})
        except ApiError as exc:
            if page == 1 and exc.status == 409 and exc.empty_repo:
                return
            raise
        if not isinstance(rows, list) or len(rows) > PAGE:
            raise ValueError("Incomplete commit history")
        for row in rows:
            sha = row["sha"]
            if not SHA.fullmatch(sha) or sha in local:
                raise ValueError("Invalid or duplicate commit")
            local.add(sha)
            commit = row["commit"]
            timestamp = (commit.get("committer") or {}).get("date") or commit["author"]["date"]
            day = _day(timestamp)
            if day > cutoff:
                pending.add(day)
            else:
                yield sha, day, (commit.get("tree") or {}).get("sha")
        if len(rows) < PAGE:
            return
        if page == 1:
            ref = rows[0]["sha"]
        page += 1


def _sources(api, path, tree, stats, blobs):
    if not tree or not SHA.fullmatch(tree):
        raise ValueError("Missing source tree")
    result = api.get(path + "/git/trees/" + tree, query={"recursive": "1"})
    if result.get("truncated") is not False or not isinstance(result.get("tree"), list):
        raise ValueError("Incomplete source tree")
    for node in result["tree"]:
        if node["type"] != "blob" or node["mode"] not in {"100644", "100755"}:
            continue
        name = node["path"].lower()
        language = LANGUAGES.get(name.rsplit(".", 1)[-1])
        if not language or EXCLUDE.search(name) or not node["size"]:
            continue
        # File counts represent paths. Language shares count identical blobs once.
        stats["sources"][language] = stats["sources"].get(language, 0) + 1
        if node["sha"] not in blobs:
            blobs.add(node["sha"])
            stats["languages"][language] = stats["languages"].get(language, 0) + node["size"]


def collect(api, repos, layout, as_of, *, pending=None):
    """Count unique commits per organization through the specified Central day."""
    if pending is None:
        pending = set()
    cutoff = date.fromisoformat(str(as_of)).isoformat()
    stats = dict(as_of=cutoff, days={}, repos=0, private=0, public=0, year_repos=0,
                 month_repos=0, merged=0, sources={}, languages={})
    seen, blobs, projects = set(), set(), set()
    for repo in repos:
        name = repo["name"]
        if name.lower() in {".github", ".github-private"}:
            continue
        full = repo["full_name"]
        if (not re.fullmatch(r"[A-Za-z0-9-]+/[A-Za-z0-9_.-]+", full)
                or full != repo["owner"]["login"] + "/" + name or name in {".", ".."}
                or full.lower() in projects or not repo["default_branch"]
                or repo["visibility"] not in {"public", "private", "internal"}):
            raise ValueError("Invalid project inventory")
        projects.add(full.lower())
        path = "/repos/" + full
        active_month = active_year = found = False
        latest_tree = None
        for sha, day, tree in _history(api, path, repo["default_branch"], cutoff, pending):
            if not found:
                latest_tree = tree
                found = True
            active_month |= day[:7] == cutoff[:7]
            active_year |= day[:4] == cutoff[:4]
            if sha not in seen:
                seen.add(sha)
                stats["days"][day] = stats["days"].get(day, 0) + 1
        if not found:
            continue
        stats["repos"] += 1
        stats["public" if repo["visibility"] == "public" else "private"] += 1
        stats["month_repos"] += active_month
        stats["year_repos"] += active_year
        if layout == "events":
            pulls = api.pages(path + "/pulls", query={"state": "closed"})
            stats["merged"] += len({pr["number"] for pr in pulls
                                    if pr["merged_at"] and _day(pr["merged_at"]) <= cutoff})
        if layout in {"studio", "ledger", "property"}:
            _sources(api, path, latest_tree, stats, blobs)
    if not seen:
        raise NoHistory("No completed project history")
    return stats
