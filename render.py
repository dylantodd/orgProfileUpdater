"""Render aggregate activity in memory, keeping the surrounding profile intact."""

from datetime import date
import hashlib
import json
import re
import xml.etree.ElementTree as ET

import art
import financial
import outlines
import simple

CARD = "assets/activity.svg"
MOBILE = "assets/activity-mobile.svg"
ASSETS = {
    "standard": (),
    "research": (),
    "studio-text": (),
    "waves": (CARD,),
    "events": (CARD,),
    "records": (CARD,),
    "ledger": (CARD, MOBILE),
    "property": (CARD, "assets/activity-compact.svg"),
    "studio": (CARD, MOBILE),
    "contact-sheet": ("assets/contact-sheet.svg",),
}
HANDLERS = {
    "studio": art.render,
    "contact-sheet": art.render,
    "events": outlines.render,
    "records": outlines.render,
    "ledger": financial.render,
    "property": financial.render,
}
STAMP = re.compile(r"(?m)^<!-- org-activity:v1 ([0-9a-f]{24}) ([0-9a-f]{24}) -->(?=\r?$)")
LINKS = re.compile(r"""(?:(?:srcset|src|href)=["'][^"']+["']|\]\([^)]+\))""")
LANGS = set(("Swift JavaScript TypeScript CSS HTML Python SQL Shell Ruby Go R PHP "
             "Rust Kotlin SCSS Less Vue Java C C++ C# Lua Dart").split())
MAX_BYTES = 1_700_000


def _require(ok, reason):
    if not ok:
        raise ValueError(reason)


def _hash(value):
    encoded = json.dumps(value, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()[:24]


def _digest(files):
    return _hash({k: v for k, v in files.items() if k != "README.md"})


def validate(stats):
    counts = {"repos", "private", "public", "merged", "month_repos", "year_repos"}
    _require(set(stats) == counts | {"as_of", "days", "sources", "languages"}, "Unexpected metric fields")
    end = date.fromisoformat(stats["as_of"])
    for key in counts:
        _require(type(stats[key]) is int and stats[key] >= 0, "Invalid count")
    _require(stats["repos"] > 0 and stats["public"] + stats["private"] == stats["repos"]
             and stats["month_repos"] <= stats["year_repos"] <= stats["repos"], "Inconsistent totals")
    for key in ("sources", "languages"):
        sizes = stats[key]
        _require(set(sizes).issubset(LANGS) and all(type(n) is int and n > 0 for n in sizes.values()),
                 "Invalid language inventory")
    _require(stats["days"] and all(date.fromisoformat(d) <= end and type(n) is int and n > 0
                                   for d, n in stats["days"].items()), "Invalid dates")


def signature(layout, stats):
    """Use the published v1 metric fingerprint. Ignore date-only refreshes."""
    if layout == "standard":
        # Only include values that are already visible in the summary.
        return _hash([sum(stats["days"].values()), len(stats["days"]), stats["repos"],
                      bool(stats["private"]), bool(stats["public"])])
    parts = {k: stats[k] for k in ("days", "repos", "private", "public", "merged")}
    if layout in {"studio", "contact-sheet", "records", "ledger", "property"}:
        parts.update(month=stats["as_of"][:7], month_repos=stats["month_repos"])
    if layout in {"studio-text", "ledger"}:
        parts.update(year=stats["as_of"][:4], year_repos=stats["year_repos"])
    if layout == "studio":
        parts["sources"] = stats["sources"]
    if layout in {"ledger", "property"}:
        parts["languages"] = stats["languages"]
    return _hash(parts)


def _canvas(svg):
    """Only accept self-contained, accessible vectors from the pinned designs."""
    _require(not re.search(r"<!|<\?|@import|javascript:|url\((?!#)", svg, re.I), "Unsafe resource")
    root = ET.fromstring(svg)
    _require(root.tag == "{http://www.w3.org/2000/svg}svg" and root.get("viewBox"), "Invalid SVG")
    _require(root.find("{*}desc") is not None and root.find("{*}title") is not None,
             "Missing accessible description")
    allowed = {"svg", "title", "desc", "defs", "style", "pattern", "path", "circle", "text", "line",
               "linearGradient", "radialGradient", "stop", "ellipse", "clipPath", "rect", "g", "use"}
    for node in root.iter():
        _require(node.tag.rsplit("}", 1)[-1] in allowed, "Unexpected SVG element")
        for attr, value in node.attrib.items():
            name = attr.rsplit("}", 1)[-1].lower()
            _require(not name.startswith("on"), "Unexpected SVG handler")
            if name in {"href", "src"}:
                _require(value.startswith("#"), "External SVG link")
    return root.get("viewBox")


def render(layout, live, stats, reference):
    """Return the complete managed files. All paths are relative to profile/."""
    _require(layout in ASSETS, "Unknown profile layout")
    validate(stats)
    paths = {"README.md", *ASSETS[layout]}
    _require(set(live) == paths, "Unexpected activity files")
    md = live["README.md"]
    _require(md.strip(), "Empty profile")
    _require(all(0 < len(v.encode()) <= MAX_BYTES for v in live.values()), "Input size out of range")
    if layout in {"standard", "research"}:
        simple.check_markers(md)

    sig = signature(layout, stats)
    previous = list(STAMP.finditer(md))
    _require(len(previous) <= 1 and md.count("<!-- org-activity:") == len(previous), "Invalid fingerprint")
    if previous:
        prior, assets = previous[0].groups()
        if layout == "standard":
            _require(md.index(simple.START) < previous[0].start() < md.index(simple.END),
                     "Fingerprint outside approved area")
        _require(_digest(live) == assets, "Graphic changed outside updater")
        if prior == sig:
            return live.copy()

    _require(set(reference) - {"README.md"} == set(ASSETS[layout]), "Expected pinned activity assets")
    if not previous:
        _require(_digest(live) == _digest(reference), "Unrecognized existing design")

    draw = HANDLERS.get(layout, simple.render)
    out = draw(layout, live.copy(), stats, reference)
    _require(set(out) == paths, "Unexpected path change")
    _require(LINKS.findall(md) == LINKS.findall(out["README.md"]), "Unexpected link edit")
    _require(draw(layout, out.copy(), stats, reference) == out, "Unstable rendering")
    for key in ASSETS[layout]:
        _require(0 < len(out[key].encode()) <= MAX_BYTES, "Output size out of range")
        old, new = _canvas(live[key]), _canvas(out[key])
        _require(old == new or layout == "studio", "Unexpected canvas change")

    marker = f"<!-- org-activity:v1 {sig} {_digest(out)} -->"
    updated = out["README.md"]
    if layout == "standard":
        newline = "\r\n" if "\r\n" in updated else "\n"
        updated = updated.replace(simple.END, marker + newline + simple.END)
    elif previous:
        updated = STAMP.sub(marker, updated)
    else:
        updated = updated.rstrip("\n") + "\n\n" + marker + "\n"
    _require(len(updated.encode()) <= MAX_BYTES, "Profile too large")
    out["README.md"] = updated
    return out
