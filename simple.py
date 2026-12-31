"""Marker-based Markdown blocks, annual totals and a vector wave strip."""

from datetime import date
import json
from pathlib import Path
import re

GLYPHS = json.loads(Path(__file__).with_name("glyphs.json").read_text(encoding="utf-8"))
START = "<!-- org-stats:start -->"
END = "<!-- org-stats:end -->"


def _change(text, pattern, value):
    result, count = re.subn(pattern, lambda _: value, text, flags=re.M)
    if count != 1:
        raise ValueError("Expected exactly one activity field")
    return result


def _qty(n, label):
    return f"{n} {label}" + ("" if n == 1 else "s")


def _scope(stats):
    if stats["private"] and stats["public"]:
        return "Public and private"
    return "Private" if stats["private"] else "Public"


def _glyphs(text, weight, size, spacing, x, y, max_width, fill, *, right=False):
    """Fit precomputed glyph outlines into the original label slot."""
    font = GLYPHS["sans"][weight]
    paths = []
    offset = 0
    last = ""
    gap = spacing * font["em"] / size
    for char in text:
        advance, outline = font["shapes"][char]
        offset += font["kern"].get(last + char, 0)
        if outline:
            paths.append(f'<path transform="translate({offset:.3f} 0)" d="{outline}"/>')
        offset += advance + gap
        last = char
    width = offset - gap
    scale = min(size / font["em"], max_width / width)
    if right:
        x -= scale * width
    else:
        y -= .35 * (size - scale * font["em"])
    transform = f"translate({x:.3f} {y:.3f}) scale({scale:.8f} {-scale:.8f})"
    return f'<g aria-label="{text}" fill="{fill}" transform="{transform}">' + "".join(paths) + "</g>"


def _waves(files, s, reference):
    path = "assets/activity.svg"
    svg = reference[path]
    start = date.fromisoformat(min(s["days"]))
    end = date.fromisoformat(s["as_of"])
    start_year = "" if start.year == end.year else f", {start.year}"
    span = f"{start:%b} {start.day}{start_year} to {end:%b} {end.day}, {end.year}"
    count = sum(s["days"].values())
    active = len(s["days"])
    peak = max(s["days"].values())
    scope = "Including private work, " if s["private"] else ""
    desc = (f"{scope}{_qty(count, 'commit')} on {_qty(active, 'active day')}, "
            f"with {_qty(peak, 'commit')} on the busiest day. Days use Central Time.")
    svg = _change(svg, '<title id="title">.*?</title>', f'<title id="title">GitHub activity | {span}</title>')
    svg = _change(svg, '<desc id="desc">.*?</desc>', f'<desc id="desc">{desc}</desc>')
    if f'<path aria-label="{span}"' not in svg:
        svg = _change(svg, r'<path aria-label="[A-Za-z]{3} \d+[^"]* to [^"]+?"[^>]+/>',
                      _glyphs(span, "Semibold", 29, .12, 1140, 59, 464, "#bce2e1", right=True))
    if not s["private"]:
        svg = _change(svg, '<path aria-label="Includes private work".*?/>', "")
        svg = _change(svg, '<circle cx="359" cy="50" [^>]+/>', "")

    slots = iter([(count, 55, 98, "#91ede0"), (active, 450, 55, "#91ede0"), (peak, 792, 52, "#ffc47c")])

    def number(match):
        value, x, width, color = next(slots)
        if value == int(match[1]):
            return match[0]
        return _glyphs(str(value), "Bold", 83, -3, x, 171, width, color)

    svg, n = re.subn(r'<path aria-label="(\d+)"[^>]+/>', number, svg)
    if n != 3:
        raise ValueError("Expected three numbers")
    alt = (f"GitHub activity from {start:%B} {start.day}{start_year} to {end:%B} {end.day}, {end.year}"
           + (", including private work" if s["private"] else "")
           + f". {_qty(count, 'commit')} across {_qty(active, 'active day')}, with {peak} on the busiest day.")
    md = _change(files["README.md"], r"^!\[GitHub activity [^\]]+\]\(\./assets/activity\.svg\)$",
                 f"![{alt}](./assets/activity.svg)")
    return {"README.md": md, path: svg}


def _studio_text(md, s, end):
    year = sum(n for day, n in s["days"].items() if day.startswith(str(end.year)))
    md = _change(md, r"^\*\*\d+ commits?\*\* · \*\*\d+ repos?\*\*(?= · )",
                 f"**{_qty(year, 'commit')}** · **{_qty(s['year_repos'], 'repo')}**")
    return _change(md, r"^These GitHub totals include [^.]+ work from January 1 through [^.]+\.$",
                   f"These GitHub totals include {_scope(s).lower()} work from January 1 through "
                   f"{end:%B} {end.day}, {end.year}.")


def check_markers(md):
    if md.count(START) != 1 or md.count(END) != 1:
        raise ValueError("Missing or duplicate opt-in markers")
    if not re.search(rf"(?ms)^{START}\r?\n.*?^{END}\r?$", md):
        raise ValueError("The two markers need separate lines in start/end order")


def _summary(md, s, end):
    """Keep every character outside the opted-in area, including CRLF endings."""
    check_markers(md)
    commits = _qty(sum(s["days"].values()), "commit")
    active = _qty(len(s["days"]), "active day")
    repos = "1 repository" if s["repos"] == 1 else f"{s['repos']} repositories"
    label = f"**{commits}** · **{active}** · **{repos}**  "
    caption = f"<sub>{_scope(s)} project activity through {end:%B} {end.day}, {end.year}.</sub>"
    left, right = md.index(START) + len(START), md.index(END)
    newline = "\r\n" if md.startswith("\r\n", left) else "\n"
    return md[:left] + newline.join(["", label, caption, ""]) + md[right:]


def render(layout, files, s, reference):
    if layout == "waves":
        return _waves(files, s, reference)
    end = date.fromisoformat(s["as_of"])
    md = files["README.md"]
    if layout == "studio-text":
        md = _studio_text(md, s, end)
    elif layout in {"research", "standard"}:
        md = _summary(md, s, end)
    else:
        raise ValueError("Unknown text layout")
    return {"README.md": md}
