"""Studio dot charts and contact sheets from pinned vector artwork."""
from datetime import date, timedelta
from math import ceil, sqrt
import re

_SOURCE_NAMES = frozenset("Swift JavaScript TypeScript CSS HTML Python SQL Shell Ruby Go R PHP Rust Kotlin SCSS Less Vue Java C C++ C# Lua Dart JSX TSX".split())
_WORDS = "zero one two three four five six seven eight nine".split()


def _plural(n, singular, plural=None):
    return singular if n == 1 else (plural or singular + "s")


def _once(text, pattern, replacement):
    result, n = re.subn(pattern, lambda m: replacement, text)
    if n != 1:
        raise ValueError(f"Expected one marker matching {pattern!r}, found {n}")
    return result


def _word(n):
    return _WORDS[n] if 0 <= n < len(_WORDS) else str(n)


def _dot_rows(items, mobile):
    """Repeat the original dashed paths, wrapping dense languages onto extra lines."""
    step, xbase, ybase, stride = (13, 32, 388, 45) if mobile else (9, 43, 309, 44)
    half = len(items) if mobile else ceil(len(items) / 2)
    groups = []
    rows = 0
    for index, (language, count) in enumerate(items):
        col, row = divmod(index, half)
        if row == 0:
            height = 0
        x, y = xbase + col * 516, ybase + height
        left = x + (186 if mobile else 170)
        right = x + (616 if mobile else 478)
        groups.append(f'<text class="language" x="{x}" y="{y}">{language}</text>')
        # Stay within the count column, even when a language has hundreds of files.
        capacity = max(1, 28 - 2 * max(0, len(str(count)) - 2))
        lines = ceil(count / capacity)
        for i in range(lines):
            dots = min(capacity, count - i * capacity)
            length = (dots - 1) * step + 1
            groups.append(f'<path class="dots" d="M{left} {y - 10 + i * 15}h{length}"/>')
        groups.append(f'<text class="count" x="{right}" y="{y}" text-anchor="end">{count}</text>')
        height += stride + (lines - 1) * 15
        rows = max(rows, height)
    return "\n".join(groups), (380 if mobile else 306) + rows


def _dot_svg(src, path, heading, description, numbers, items, file_count, repo_count):
    mobile = "mobile" in path
    rows, height = _dot_rows(items, mobile)
    src = _once(src, r'(?<=<title id="title">)[^<]+', "Studio activity. " + heading)
    src = _once(src, r'(?<=<desc id="desc">)[^<]+', description)
    src = _once(src, r'(?<=y="60" text-anchor="end">)[^<]+', heading.split(". ", 1)[0])
    size_label = f"{file_count} {_plural(file_count, 'file')}" + (" across " if mobile else " · ")
    size_label += f"{repo_count} {_plural(repo_count, 'repository', 'repositories')}"
    src = _once(src, r'(?<=>)\d+ files [^<]+', size_label)
    orig_height = 740 if mobile else 482
    src = src.replace(f' {orig_height}"', f' {height}"').replace(f'height="{orig_height}"', f'height="{height}"')
    src = src.replace(f'height="{orig_height-2}"', f'height="{height-2}"')
    src = _once(src, r'(?<=<g id="source-files">\n)[\s\S]+?(?=\n</g>)', rows)
    values = iter(zip(numbers, ["commit", "active day", "active repo" if mobile else "repo updated"]))

    def metric(match):
        number, label = next(values)
        unit = _plural(number, label, "repos updated" if label == "repo updated" else None)
        num_tag, unit_tag = match.groups()
        digits = len(str(number))
        if mobile:
            if digits > 4:
                num_tag = num_tag[:-1] + f' style="font-size:{255 // digits}px">'
        else:
            # Reserve the label space even when the count crosses a power of ten.
            x = int(re.search(r'x="(\d+)"', num_tag)[1])
            limit = 116 if label == "commit" else 94
            width = min(limit, 36 * digits)
            if 36 * digits > limit:
                num_tag = num_tag[:-1] + f' style="font-size:{int(width / digits * 1.72)}px">'
            unit_tag = re.sub(r'x="\d+"', f'x="{x+width+20}"', unit_tag)
        return f'{num_tag}{number}</text>\n{unit_tag}{unit}</text>'

    src, n = re.subn(r'(<text class="number"[^>]*>)\d+</text>\n(<text class="unit"[^>]*>)[^<]+</text>', metric, src)
    if n != 3:
        raise ValueError("Studio metric template changed")
    return src


def _studio(files, s, cutoff, start, days, reference):
    repo_count = s['repos']
    items = sorted(((lang, n) for lang, n in s["sources"].items() if n), key=lambda it: (-it[1], it[0]))
    if not items or any(lang not in _SOURCE_NAMES or type(n) is not int or n < 1 for lang, n in items):
        raise ValueError("Missing or unrecognized Studio source statistics")
    file_count = sum(n for _, n in items)
    languages = ", ".join(f"{n} {lang}" for lang, n in items) + "."
    month = [n for d, n in days.items() if d >= cutoff.replace(day=1)]
    nums = (sum(month), len(month), s['month_repos'])
    commits, active, updated = nums
    day_span = "1" if cutoff.day == 1 else f"1–{cutoff.day}"
    label = f"{cutoff:%b} {day_span}, {cutoff.year}"
    heading = (f"{label}. {commits} {_plural(commits, 'commit')} on {active} {_plural(active, 'day')} "
               f"across {updated} {_plural(updated, 'repository', 'repositories')}.")
    all_repos = f"all {repo_count} repositories" if repo_count != 1 else "1 repository"
    description = (f"Source files across {all_repos} on {cutoff:%B} {cutoff.day}, {cutoff.year}. "
                   f"Each dot represents one file. {languages}")
    alt = f"{heading} {file_count} source {_plural(file_count, 'file')} across {all_repos}. {languages}"
    md, n = re.subn(r'(<img\b(?=[^>]*src="\./assets/activity\.svg")[^>]*\balt=")[^"]*',
                    lambda m: m[1]+alt, files["README.md"])
    if n != 1:
        raise ValueError("Studio activity image missing or ambiguous")
    count = sum(days.values())
    scope = "public and private" if s['public'] and s['private'] else ("public" if s['public'] else "private")
    statement = f"**{count} {_plural(count, 'commit')}** across {scope} {_plural(repo_count, 'repository','repositories')} since {start:%B %Y}."
    # Keep everything after this one sentence, including any new hand-written copy.
    md = _once(md, r'\*\*\d+ commits?\*\* across (?:public and private|public|private) repositor(?:ies|y) since [A-Za-z]+ \d{4}\.', statement)
    files['README.md'] = md
    for key in ("assets/activity.svg", "assets/activity-mobile.svg"):
        files[key] = _dot_svg(reference[key], key, heading, description, nums, items, file_count, repo_count)
    return files


def _contact_sheet(src, total, gold):
    """Sample the 38 blue and 13 gold coastal frames, one image per commit."""
    originals = re.findall(r'^<g class="print"[^\n]*</g>$', src, re.M)
    if len(originals) != 51:
        raise ValueError("Original contact sheet template changed")
    if total > 14000:
        raise ValueError("Contact sheet would exceed supported file size")
    rows = max(1, round(sqrt(total * 3 / 17)))
    columns = ceil(total / rows)
    scale = min(1, 1456 / (86 * columns - 6), 244 / (84 * rows - 8))
    chosen = []
    for first, last, number in ((0, 37, total - gold), (38, 50, gold)):
        for j in range(number):
            chosen.append(first + round((last - first) * j / max(1, number - 1)))
    # Keep the first 51 frames byte-compatible with the original artwork. Once
    # several need to be repeated, reuse the source scenes via local references.
    reuse = total > 64
    if reuse:
        defs = []
        for frame in sorted(set(chosen)):
            defs.append(re.sub(r'class="print" transform="[^"]+"', f'id="scene{frame}"', originals[frame], count=1))
        src = src.replace("<svg ", '<svg xmlns:xlink="http://www.w3.org/1999/xlink" ', 1)
        src = src.replace("</defs>", "\n".join(defs) + "\n</defs>", 1)
    prints = []
    for i, frame in enumerate(chosen):
        row, col = divmod(i, columns)
        width = 86 * min(columns, total - row * columns) - 6
        x = 780 + scale * (86 * col - width / 2)
        y = 346 + scale * (84 * row - (84 * rows - 8) / 2)
        transform = f"translate({x:g} {y:g})"
        if scale != 1:
            transform += f" scale({scale:.7g})"
        if reuse:
            prints.append(f'<g class="print" transform="{transform}"><use xlink:href="#scene{frame}"/></g>')
        else:
            prints.append(re.sub(r'translate\([^)]*\)', transform, originals[frame], count=1))
    return src.replace("\n".join(originals), "\n".join(prints))


def _frames(files, s, cutoff, start, days, reference):
    key = "assets/contact-sheet.svg"
    src = reference[key]
    previous = cutoff.replace(day=1) - timedelta(days=1)
    total = sum(days.values())
    gold = sum(n for d, n in days.items() if d >= previous.replace(day=1))
    label = f"{previous:%b} + {cutoff:%b %Y}"
    span = f"{previous:%B} and {cutoff:%B %Y}"
    if previous.year != cutoff.year:
        label = f"{previous:%b} ’{previous:%y} + {cutoff:%b} ’{cutoff:%y}"
        span = f"{previous:%B %Y} and {cutoff:%B %Y}"
    repos, active = s['repos'], s['month_repos']
    scope = "private " if not s["public"] else ("public " if not s["private"] else "")
    noun = _plural(repos, 'repository', 'repositories')
    kinds = f"{scope}{noun}"
    count = _word(repos)
    date_text = f"{cutoff:%B} {cutoff.day}, {cutoff.year}"
    recent = f"{span} through {cutoff:%B} {cutoff.day}"
    timespan = f"{start:%B %Y} to {date_text}"
    month = f"{cutoff:%B %Y}"
    subject = f"All {count} of our {kinds}" if active == repos else f"{_word(active).capitalize()} of our {count} {kinds}"
    statement = f"{subject} received updates in {month}."
    if repos == 1:
        statement = f"Our {kinds} received {'updates' if active else 'no updates'} in {month}."
    commit_label = _plural(total, 'commit')
    gold_label = f"{gold} {_plural(gold, 'commit')} in {span}"
    frame_label = (f"The {gold} gold frames represent commits in {recent}." if gold > 1 else
                   f"The gold frame represents a commit in {recent}." if gold else f"No commits in {recent}.")
    scene_note = (f"The last {gold} frames in gold represent {recent}." if gold > 1 else frame_label)
    month_note = (f"All {count} repositories had commits in {cutoff:%B}."
                  if active == repos and repos > 1 else statement)
    desc = (f"A contact sheet of {total} illustrated coastal {_plural(total, 'view')}, one per distinct commit on "
            f"the default branches of {count} {kinds}. {scene_note} {month_note}")
    src = _once(src, r'(?<=studio development, )[^<]+(?=</title>)', timespan)
    src = _once(src, r'(?<=<desc id="desc">)[^<]+', desc)
    counters = iter((repos, total, gold))
    src, n = re.subn(r'(<text class="count(?: gold)?"[^>]*>)\d+(?=</text>)',
                     lambda m: m[1]+str(next(counters)), src)
    if n != 3:
        raise ValueError("Contact sheet metric template changed")
    repo_label = (scope + _plural(repos, "repo")).capitalize()
    src = src.replace('>Private repos</text>', f'>{repo_label}</text>')
    src = _once(src, r'(?<=>)[A-Za-z]+ \+ [A-Za-z]+ \d{4}(?=</text>)', label)
    files[key] = _contact_sheet(src, total, gold)
    alt = f"{count.capitalize()} {kinds} and {total} distinct {commit_label} since {start:%B %Y}. {frame_label}"
    note = f"*One frame per default-branch commit from {start:%B %Y} through {date_text}."
    note += f" Gold marks the {gold_label}.*" if gold else f" No commits in {span}.*"
    md = _once(files["README.md"], r'!\[[^\]\n]*\]\(\./assets/contact-sheet\.svg\)', f"![{alt}](./assets/contact-sheet.svg)")
    # Only replace our own generated sentences. Leave custom prose untouched.
    md = re.sub(r'\b(?:All \w+ of our|\w+ of our \w+|Our) (?:(?:private|public) )?repositor(?:y|ies) received (?:no )?updates in [A-Za-z]+ \d{4}\.', lambda _: statement, md, count=1)
    md = re.sub(r'(?m)^\*One frame per default-branch commit from [^.\n]+\. (?:Gold marks the|No commits in) [^.\n]+\.\*', lambda _: note, md, count=1)
    files['README.md'] = md
    return files


def render(layout, files, s, reference):
    """Regenerate only the activity assets and their corresponding numeric labels."""
    cutoff = date.fromisoformat(s["as_of"])
    days = {date.fromisoformat(d): n for d, n in s['days'].items() if n}
    if not days or max(days) > cutoff or min(days.values()) < 1 or s['repos'] < 1:
        raise ValueError("Incomplete or out-of-range profile activity")
    if s['private'] + s['public'] != s['repos'] or not 0 <= s['month_repos'] <= s['repos']:
        raise ValueError("Inconsistent repository counts")
    draw = {"studio": _studio, "contact-sheet": _frames}[layout]
    return draw(dict(files), s, cutoff, min(days), days, reference)
