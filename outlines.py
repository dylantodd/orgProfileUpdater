"""Activity cards that use outlined type. No font files required at refresh time."""
from datetime import date
from simple import GLYPHS
import re

CARD = "assets/activity.svg"
RECORDS = "records"
EVENTS = "events"


def _one(pattern, source, replace):
    result, n = re.subn(pattern, replace, source, flags=re.M)
    if n != 1:
        raise ValueError("Unexpected activity template, refusing partial replacement")
    return result


def _qty(n, thing, plural=None):
    return f"{n} {thing if n == 1 else plural or thing + 's'}"


def _digits(n, font, tracking):
    """Use one vector path for each numeral, with the original word spacing."""
    if not isinstance(n, int) or n < 0:
        raise ValueError("Activity must be a nonnegative integer")
    glyphs = []
    x = 0
    for number in str(n):
        advance, path = font[int(number)]
        glyphs.append(f'<path transform="translate({x} 0)" d="{path}"/>')
        x += advance + tracking
    return x - tracking, ''.join(glyphs)


def _events_values(svg, values):
    # Maintain the optical center of each icon-and-number pair. Limit an
    # unusually large total to 205px so it never crosses a ticket perforation.
    queue = iter(values)
    def number(m):
        curr = next(queue)
        if int(m['old']) == curr:
            return m[0]
        width, paths = _digits(curr, GLYPHS["events"], -32)
        scale = min(0.08333333, 205 / width)
        shift = (len(m['old']) * 50 - scale * width) / 2
        icon = m['icon'].replace(f"translate({m['iconx']} 66)", f"translate({float(m['iconx']) + shift:.3f} 66)")
        x = float(m['textx']) + shift
        y = 66 + 350 * scale
        return (icon + f'<g transform="translate({x:.3f} {y:.3f}) scale({scale:.8f} -{scale:.8f})" '
                f'fill="#252C29"><title>{curr}</title>{paths}</g>')
    svg, count = re.subn(
        r'(?P<icon><g transform="translate\((?P<iconx>\d+) 66\).*?</g>)'
        r'<g transform="translate\((?P<textx>[.\d]+) 95\).*?<title>(?P<old>\d+)</title>.*?</g>', number, svg)
    if count != 3:
        raise ValueError("Expected three activity numbers")
    for value, label in zip(values, ("Commits", "Merged PRs", "Private repos")):
        if value == 1:
            # The last letter in all three labels is a single outlined s.
            def singular(m):
                x = float(m[1]) + 9
                return (f'<g transform="translate({x:.2f} 142{m[2]}<title>{label[:-1]}</title>'
                        f'<path fill="#252C29" d="{m[3].rsplit("M", 1)[0]}"/></g>')
            svg = _one(r'<g transform="translate\(([\d.]+) 142(\) scale\([^)]+\)">)'
                       f'<title>{label}</title>' + r'<path fill="#252C29" d="([^"]+)"/></g>', svg, singular)
    return svg


def _events(readme, svg, stats, cutoff):
    commits, merged, private = sum(stats['days'].values()), stats['merged'], stats['private']
    total = stats['repos']
    if private + stats['public'] != total:
        raise ValueError("Incomplete visibility counts")
    qualifier = "private " if private == total else "public " if not private else ""
    sources = _qty(total, qualifier + 'repository', qualifier + 'repositories')
    if not qualifier:
        sources += f", including {private} private"
    title = "Development across " + (qualifier or 'public and private ') + "repositories"
    scope = qualifier.capitalize() if qualifier else "Public and private "
    desc = (f"Through {cutoff}. {_qty(commits, 'commit')} on default branches and "
            f"{_qty(merged, 'merged pull request')} across {sources}. The public profile is excluded.")
    alt = f"{_qty(commits, 'commit')} and {_qty(merged, 'merged pull request')} across {sources}."
    readme = _one(r'^!\[\d+ commits? and \d+ merged pull requests? across [^\]\n]+\](?=\(\./assets/activity\.svg\))',
                  readme, f'![{alt}]')
    readme = _one(r'^<sub>(?:Private|Public(?: and private)?) repository activity through [A-Za-z]+ \d+, \d{4}\.',
                  readme, f'<sub>{scope}repository activity through {cutoff}.')
    svg = _one(r'(<title id="title">)[^<]+', svg, lambda m: m[1]+title)
    svg = _one(r'(<desc id="desc">)[^<]+', svg, lambda m: m[1]+desc)
    return readme, _events_values(svg, (commits, merged, private))


def _hexagon(n):
    # Retain the original thread's entry/exit points and dashed hexagon.
    # For busy years summarize evenly spaced groups instead of overlapping dots.
    size = max(1, (n + 23) // 24)
    markers = (n + size - 1) // size
    vertices = [(-89,-6),(-43,-55),(43,-55),(89,-6),(43,48),(-43,48),(-89,-6)]
    radius = min(12.5, 128 / max(markers, 1))
    dots = []
    for i in range(markers):
        side, remainder = divmod(6*i, markers)
        x, y = [a+(b-a)*remainder/markers for a,b in zip(vertices[side], vertices[side+1])]
        pos = f'cx="{x:.2f}" cy="{y:.2f}"'
        dots.append(f'      <circle {pos} r="{radius:.2f}" fill="#f9f6ee"/>')
        dots.append(f'      <circle {pos} r="{radius*5.7/12.5:.2f}" fill="#c5311b" stroke="none"/>')
    description = (f'{_qty(markers, "marker")} representing up to {size} commits each' if size>1 else
                   _qty(markers, 'commit marker'))
    return ('\n'.join(dots)+'\n' if dots else ''), description


def _records_count(svg, n):
    # Only change the first glyph of "6 commits". Keep the original lettering.
    if n == 6:
        return svg
    def label(m):
        base = 43/2000
        width, paths = _digits(n, GLYPHS["records"], -40)
        delta = (width-GLYPHS["records"][6][0])*base
        lettering = m[1].split('Z', 1)[1]
        if n == 1:
            lettering = lettering.rsplit('M', 1)[0]
        span = 195.56 + delta - (19 if n == 1 else 0)
        fit = min(1, 342/span)
        return (f'<g transform="translate(995 228) scale({fit:.6f}) translate({-span/2:.3f} 0)" fill="#101719">'
                f'<g transform="scale({base} -{base})">{paths}</g>'
                f'<path transform="translate({delta:.3f} 0)" d="{lettering}"/></g>')
    return _one(r'<path transform="translate\(897\.22 228\)" fill="#101719" d="([^"]+)"/>', svg, label)


def _records(readme, svg, stats, end, cutoff):
    dates = {d:n for d,n in stats['days'].items() if d.startswith(f"{end.year}-") and n>0}
    n = sum(dates.values())
    current = sum(count for d,count in dates.items() if d[:7] == end.isoformat()[:7])
    word = 'six' if n == 6 else str(n)
    commits = word + (' project commit' if n == 1 else ' project commits')
    readme = _one(r'^(!\[[^\]\n]+ and )(?:six|\d+) project commits?\.(?=\]\(\./assets/activity\.svg\))',
                  readme, lambda m: m[1]+commits+'.')
    date_header = f'*{end.year} through {end:%B} {end.day} · '
    activity = (_qty(len(dates), 'active day') +
                (f', with {current} of {n} commits in {end:%B}.' if n>1 else
                 f', with {_qty(current, "commit")} in {end:%B}.' if n else ' so far.'))
    readme = _one(r'^\*\d{4} through [A-Za-z]+ \d+ · [^\n.]+\.(?= We count commits on the default branches)',
                  readme, date_header + activity)
    dots, caption = _hexagon(n)
    if n == 6:
        caption = 'six commit markers'
    else:
        svg = _one(r'^      <circle cx="-89" cy="-6" r="12\.5"[^\n]*\n(?:      <circle [^\n]+\n){11}', svg, dots)
    svg = _one(r'(<desc id="desc">[^<]+ and )six project commits through [^<.]+\. The thread joins two research briefs, an archive and six commit markers\.',
               svg, lambda m: m[1]+commits+' through '+cutoff+'. The thread joins two research briefs, an archive and '+caption+'.')
    return readme, _records_count(svg, n)


def render(layout, files, s, reference):
    if layout not in (RECORDS, EVENTS):
        raise ValueError("Unknown outline renderer")
    end = date.fromisoformat(s['as_of'])
    cutoff = f"{end:%B} {end.day}, {end.year}"
    base = reference[CARD]
    if layout == RECORDS:
        md, svg = _records(files['README.md'], base, s, end, cutoff)
    else:
        md, svg = _events(files['README.md'], base, s, cutoff)
    return {**files, 'README.md':md, CARD:svg}
