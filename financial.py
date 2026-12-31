"""Quarterly activity, material bars and source mix from aggregate statistics."""

import calendar
import html
import math
import re
from collections import Counter
from datetime import date

from simple import GLYPHS

LEDGER = 'ledger'
PROPERTY = 'property'
NUMBERS = 'zero one two three four five six seven eight nine ten eleven twelve'.split()


def _word(n):
    return NUMBERS[n] if n < len(NUMBERS) else str(n)


def _unit(n, one, many=None):
    return one if n == 1 else many or one + 's'


def _long(d):
    return f'{calendar.month_name[d.month]} {d.day}, {d.year}'


def _short(d):
    return f'{calendar.month_abbr[d.month]} {d.day}, {d.year}'


def _once(text, pattern, replace):
    result, count = re.subn(pattern, replace, text)
    if count != 1:
        raise ValueError(f'Expected one match at {pattern[:55]!r}, got {count}')
    return result


def _alt(md, desc):
    return _once(md, r'(<img src="\./assets/activity\.svg"[^>]*? alt=")[^"]*(")',
                 lambda m: m[1] + html.escape(desc) + m[2])


def _mix(s):
    """Retain four original colour slots. Use the last for the tail if needed."""
    sizes = sorted(((k, v) for k, v in s['languages'].items() if v), key=lambda x: (-x[1], x[0]))
    if not sizes or any(not isinstance(n, int) or n <= 0 for _, n in sizes):
        raise ValueError('Missing or invalid language data')
    if len(sizes) > 4:
        sizes = sizes[:3] + [('Other', sum(n for _, n in sizes[3:]))]
    total = sum(n for _, n in sizes)
    # Divide exactly 1,000 tenths of one percent. Draw area from the raw bytes.
    tenths = [1000*n // total for _, n in sizes]
    order = sorted(range(len(sizes)), key=lambda i: -(1000*sizes[i][1] % total))
    for i in order[:1000-sum(tenths)]:
        tenths[i] += 1
    return total, [(lang, n, f'{t / 10:.1f}%') for (lang, n), t in zip(sizes, tenths)]


def _ledger_label(x, y, size, text, cls='', anchor='middle', weight=700):
    return (f'<text x="{x}" y="{y}" font-size="{size}" text-anchor="{anchor}" '
            f'class="{cls}" font-weight="{weight}">{html.escape(str(text))}</text>')


def _quarter(d):
    return 4*d.year + (d.month-1)//3


def _quarters(days, end):
    totals = Counter()
    for d, n in days.items():
        totals[_quarter(d)] += n
    return [(q//4, q%4+1, totals[q]) for q in range(_quarter(end)-5, _quarter(end)+1)]


def _bars(periods, small):
    width = 542 if small else 512
    step = (width-8)//6
    # Use the existing 144 px height and leave room for the count above each bar.
    peak = max(n for _, _, n in periods)
    max_y = 5*max(1, math.ceil(peak/5))
    parts, years = [], {}
    for i, (year, quarter, n) in enumerate(periods):
        center = 8 + step*(i+.5)
        years.setdefault(year, []).append(center)
        h = round(144*n/max_y, 1)
        y = round(187-h, 1)
        last = i == 5
        if n:
            coords = f'x="{center-25}" y="{y}" width="50" height="{h}"/>'
            parts.append(f'<rect id="bar-{i}" class="{"recent" if last else "chart"}" {coords}')
            if last:
                parts.append(f'<rect fill="url(#etch)" {coords}')
        size = min(24, 105//len(str(n)))
        parts.append(_ledger_label(center, f'{y-11:.1f}', size, n, 'accent' if last else ''))
        parts.append(_ledger_label(center, 222, 22, f'Q{quarter}', 'minor'))
    parts.append(f'<path d="M0 187H{width}" class="line" stroke-width="2" fill="none"/>')
    for year, xs in years.items():
        start = int(xs[0] - step/2 + 4)
        length = step*len(xs)-8
        parts.append(f'<path d="M{start} 239h{length}" class="rule" stroke-width="2" fill="none"/>')
        parts.append(_ledger_label(start+length/2, 271, 23, year, 'minor', weight=400))
    return '\n'.join(parts)


def _donut(total, mix, small):
    def pos(angle, radius):
        return 111+radius*math.sin(angle), 153-radius*math.cos(angle)
    drawn, marks, output = 0, [], []
    for i, (_, amount, _) in enumerate(mix):
        if amount == total:
            output.append('<circle id="arc-0" class="series0" fill="none" stroke="currentColor" '
                          'stroke-width="35" cx="111" cy="153" r="91"/>')
            continue
        start = math.tau*drawn/total
        drawn += amount
        finish = math.tau*drawn/total
        x, y = pos(start, 91)
        u, v = pos(finish, 91)
        output.append(f'<path id="arc-{i}" class="series{i}" fill="none" stroke="currentColor" '
                      f'stroke-width="35" d="M{x:.5f} {y:.5f}A91 91 0 {int(amount*2>total)} 1 {u:.5f} {v:.5f}"/>')
        x, y = pos(start, 72)
        u, v = pos(start, 111)
        marks.append(f'<path d="M{x:.2f} {y:.2f}L{u:.2f} {v:.2f}" class="cut" stroke-width="2.8" fill="none"/>')
    output += marks
    exponent = min(3, (len(str(total))-1)//3)
    value = f'{total / (1000**exponent):.1f}' if exponent else str(total)
    output.append(_ledger_label(111, 152, 39 if len(value)<=5 else 32, value, 'serif', weight=400))
    output.append(_ledger_label(111, 187, 22, ['B','kB','MB','GB'][exponent], 'minor'))
    right = 552 if small else 512
    for i, (name, _, pct) in enumerate(mix):
        y = 79 + i*55
        output.append(f'<rect x="254" y="{y-16}" width="16" height="16" rx="3" class="series{i}" fill="currentColor"/>')
        label_size = min(25, int((right-374)/(0.55*len(name))))
        output.append(_ledger_label(283, y, label_size, name, anchor='start'))
        output.append(_ledger_label(right, y, 25, pct, anchor='end', weight=400))
        if i+1 < len(mix):
            output.append(f'<path d="M254 {y+19}H{right}" class="rule" stroke-width="1.3" fill="none"/>')
    return '\n'.join(output)


def _ledger(files, s, days, end, total, mix, reference):
    N = s['repos']
    private = 'private ' if N == s['private'] else ''
    numbers = [N, sum(days.values()), len(days), len({(d.year,d.month) for d in days})]
    names = [private+_unit(N, 'repository', 'repositories'), _unit(numbers[1], 'commit'),
             _unit(numbers[2], 'active day'), _unit(numbers[3], 'active month')]
    periods = _quarters(days, end)
    values = [str(n) for y,q,n in periods]
    code = ', '.join(f'{name} {pct}' for name, _, pct in mix)
    desc = (f'{N} {names[0]}, {numbers[1]} {names[1]}, {numbers[2]} {names[2]} and {numbers[3]} {names[3]}. '
            f'Quarterly commits from Q{periods[0][1]} {periods[0][0]} through {_long(end)} were '
            + ', '.join(values[:-1]) + ' and ' + values[-1] + f'. Code by file size was {code}.')
    lead = ('Our software repositories are private.' if private else
            'Our software spans public and private repositories.' if s['private'] else
            'Our software repositories are public.')
    intro = (f'{lead} We updated {_word(s["year_repos"]) if s["year_repos"] else "none"} of the {_word(N)} in {end.year}, '
             f'including {_word(s["month_repos"])} in {calendar.month_name[end.month]}.')
    if not s['month_repos']:
        intro = intro.split(', including')[0] + '.'
    if N == 1:
        intro = f'Our software repository is {"private" if private else "public"}. Its latest commit was on {_long(max(days))}.'
    md = _once(files['README.md'],
               r'(?m)^Our software (?:(?:repositories are (?:private|public)|spans public and private repositories)\. '
               r'We updated \w+ of the \w+ in [0-9]{4}(?:, including \w+ in [A-Za-z]+)?'
               r'|repository is (?:private|public)\. Its latest commit was on [A-Za-z]+ \d+, \d{4})\.$',
               lambda _: intro)
    result = {'README.md': _alt(md, desc)}
    for small, path in [(False, 'assets/activity.svg'), (True, 'assets/activity-mobile.svg')]:
        svg = reference[path]
        svg = _once(svg, r'<desc id="detail">.*?</desc>', lambda _: f'<desc id="detail">{html.escape(desc)}</desc>')
        span = f'{min(days):%b %Y} to {_short(end)}'
        svg = _once(svg, r'(?<=>)[A-Za-z]+ \d{4} to [A-Za-z]+ \d+, \d{4}(?=</text>)', lambda _: span)
        # The original text elements set the desktop and compact positions and type scale.
        start = svg.index('<text x="163" y="176"' if small else '<text x="165" y="145"')
        midpoint = svg.index('<g id="quarters"')
        stats = iter(v for pair in zip(numbers, [n[0].upper()+n[1:] for n in names]) for v in pair)
        header = re.sub(r'(?<=>)[^<>]+(?=</text>)', lambda _: str(next(stats)), svg[start:midpoint])
        svg = svg[:start]+header+svg[midpoint:]
        svg = _once(svg, r'(?s)(>Commits by quarter</text>\n).*?(?=</g>)',
                    lambda m: m[1]+_bars(periods, small)+'\n')
        svg = _once(svg, r'(?s)(>Code mix by size</text>\n).*?(?=</g>)',
                    lambda m: m[1]+_donut(total, mix, small)+'\n')
        result[path] = svg
    return result


# Outlined lining numerals from Cormorant Garamond Regular. This matches the
# original lettering and keeps the SVG and renderer independent of installed fonts.
_DIGITS = GLYPHS['property']


def _outlined(value, x, y, small, max_width):
    """Scale long totals within their columns without overlapping the labels."""
    nominal = .085 if small else .087
    width = sum(_DIGITS[d][0] for d in str(value))
    scale = min(nominal, max_width/width)
    if small:
        x -= width*scale/2
    else:
        y -= (nominal-scale)*315
    parts = [f'<g transform="translate({x:.2f} {y:g}) scale({scale:.7f} {-scale:.7f})" class="ink" '
             f'stroke="currentColor" stroke-width="{8 if small else 7}" stroke-linejoin="round">'
             f'<title>{value}</title>']
    offset = 0
    for digit in str(value):
        advance, path = _DIGITS[digit]
        parts.append(f'<path transform="translate({offset} 0)" d="{path}"/>')
        offset += advance
    return ''.join(parts) + '</g>', width*scale


def _property_label(x, y, size, value, anchor='start', cls='ink'):
    return (f'<text x="{x}" y="{y}" text-anchor="{anchor}" font-size="{size}" class="{cls}" '
            f'letter-spacing="0" font-weight="400">{html.escape(str(value))}</text>')


def _property_numbers(values, labels, small):
    output = []
    for i, (value, label) in enumerate(zip(values, labels)):
        if small:
            x = (101, 280, 459)[i]
            output.append(_outlined(value, x, 166, True, 140)[0])
            for row, name in enumerate(label.split(' ', 1)):
                output.append(_property_label(x, 213+29*row, 24, name, 'middle'))
        else:
            x, right, gap = [(54, 381, 29), (441, 732, 34), (795, 1146, 30)][i]
            # Reserve at least 75 px for the number in the narrowest case.
            width = max(75, right-x-gap-12*len(label))
            outline, used = _outlined(value, x, 190, False, width)
            left = int(round(x+used+gap))
            output.append(outline)
            output.append(_property_label(left, 177, min(26, int((right-left)/(.48*len(label)))), label))
    return '\n'.join(output)


def _materials(small, total, mix):
    def sample(i, left, top, width, height):
        xywh = f'x="{left:.4f}" y="{top}" width="{width:.4f}" height="{height}"'
        return f'<rect {xywh} class="mix{i}"/><rect {xywh} fill="url(#material-{i})"/>'
    x, y, w = (28, 280, 504) if small else (54, 235, 1092)
    pieces, keys = [], []
    consumed = 0
    for i, (language, amount, percent) in enumerate(mix):
        left = round(x+w*consumed/total, 4)
        consumed += amount
        right = round(x+w*consumed/total, 4)
        pieces.append(f'<g id="bar-{i}"><title>{html.escape(language)} {percent}</title>'
                      + sample(i, left, y, right-left, 40) + '</g>')
        if small:
            start, end, s, baseline, sz = 68, 532, 26, 364+i*46, 24
            keys.append(sample(i, 28, baseline-20, sz, sz))
        else:
            left, end = [(54,272), (321,592), (638,874), (918,1146)][i]
            start, baseline, sz = left+36, 331, 23
            s = min(25, int((end-start-85)/(.55*len(language))))
            keys.append(sample(i, left, 310, sz, sz))
        keys.extend([_property_label(start, baseline, s, language),
                     _property_label(end, baseline, 26 if small else 25, percent, 'end', 'soft')])
    return ''.join(pieces)+'\n'+'\n'.join(keys)


def _property(files, s, days, end, total, mix, reference):
    repos, commits = s['repos'], sum(days.values())
    month = sum(n for d, n in days.items() if (d.year,d.month)==(end.year,end.month))
    label = 'Private' if repos == s['private'] else 'Public' if not s['private'] else 'Project'
    scope = label.lower()
    repo_unit = _unit(repos, 'repository', 'repositories')
    commit_unit = _unit(commits, 'commit')
    since, name = f'{min(days):%B %Y}', calendar.month_name[end.month]
    desc = (f'Development activity through {_long(end)}. {_word(repos).capitalize()} {scope} '
            f'{repo_unit} and {commits} {commit_unit} since {since}, including {month} in {name}. '
            'Source files by size are ')
    shares = [f'{pct} {lang}' for lang, _, pct in mix]
    desc += (', '.join(shares[:-1]) + ' and ' if len(shares)>1 else '') + shares[-1]+'.'
    md = _alt(files['README.md'], desc)
    branch_unit = _unit(repos, 'branch', 'branches')
    md = _once(md, r'(<sub>Commit counts cover the default )branch(?:es)? of our '
               r'(?:private|public|project) repositor(?:y|ies) since [A-Za-z]+ [0-9]{4}\.',
               lambda m: f'{m[1]}{branch_unit} of our {scope} {repo_unit} since {since}.')
    result = {'README.md': md}
    for small, path in [(False, 'assets/activity.svg'), (True, 'assets/activity-compact.svg')]:
        svg = reference[path]
        svg = _once(svg, r'<desc id="description">.*?</desc>', lambda _: f'<desc id="description">{html.escape(desc)}</desc>')
        svg = _once(svg, r'[A-Za-z]+ \d+, \d{4}(?=</title>)', lambda _: _long(end))
        svg = _once(svg, r'(?<=>)[A-Za-z]+ \d+, \d{4}(?=</text>)',
                    lambda _: _short(end) if small else _long(end))
        labels = (label+' '+repo_unit, 'Total '+commit_unit, name+' '+_unit(month, 'commit'))
        start = svg.index('<g transform="translate(81.07' if small else '<g transform="translate(54.00')
        stop = svg.index('<line class="faint"', start)
        svg = svg[:start]+_property_numbers((repos, commits, month), labels, small)+'\n'+svg[stop:]
        svg = svg[:svg.index('<g id="bar-0">')] + _materials(small, total, mix) + '\n</svg>\n'
        result[path] = svg
    return result


def render(layout, files, s, reference):
    end = date.fromisoformat(s['as_of'])
    days = {date.fromisoformat(d): n for d,n in s['days'].items() if n}
    if not days or max(days)>end or min(days.values())<1:
        raise ValueError('Incomplete or invalid dated commit statistics')
    if s['repos'] < 1 or s['private'] + s['public'] != s['repos']:
        raise ValueError('Incomplete repository inventory')
    draw = {LEDGER: _ledger, PROPERTY: _property}[layout]
    result = draw(files, s, days, end, *_mix(s), reference)
    if result.keys() - files.keys():
        raise ValueError('Source profile has changed, missing one of the tracked files')
    return {**files, **result}
