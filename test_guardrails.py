"""Exercise profile editing only against synthetic Markdown and minimal SVGs."""

import os
from pathlib import Path
import unittest

from render import ASSETS, CARD, render
from simple import END, START


def metrics(**changes):
    stats = dict(as_of="2026-12-29", repos=2, private=1, public=1,
                 year_repos=2, month_repos=1, days={"2026-09-27": 3, "2026-12-13": 10},
                 languages={"Python": 160}, sources={"Python": 4}, merged=3)
    stats.update(changes)
    return stats


def profile(text):
    return {"README.md": text}


def waves():
    # This exercises the placement slots without copying the original art.
    svg = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1200 248">
<title id="title">Activity</title>
<desc id="desc">Totals</desc>
<path aria-label="Includes private work" d="M0 0"/>
<circle cx="359" cy="50" r="1"/>
<path aria-label="Jan 1 to Jan 8, 2026" d="M0 0"/>
<path aria-label="9" d="M0 0"/>
<path aria-label="2" d="M0 0"/>
<path aria-label="5" d="M0 0"/>
</svg>"""
    return {"README.md": "![GitHub activity summary](./assets/activity.svg)\n", CARD: svg}


class GuardTests(unittest.TestCase):
    def test_preserve_everything_outside_standard_block(self):
        for nl in ["\n", "\r\n"]:
            prefix = "# A project" + nl + START + nl
            suffix = END + nl + "[Visit](https://example.org)" + nl
            live = profile(prefix + suffix)
            first = render("standard", live, metrics(), {})
            md = first["README.md"]
            self.assertTrue(md.startswith(prefix))
            self.assertTrue(md.endswith(suffix))
            self.assertIn("**13 commits** · **2 active days** · **2 repositories**", md)
            self.assertEqual(md.count("<!-- org-activity:"), 1)
            self.assertNotIn("\n", md.replace(nl, ""))
            self.assertEqual(first, render("standard", first, metrics(as_of="2026-12-31"), {}))
            new = render("standard", first, metrics(days={"2026-11-01": 1}), {})
            self.assertIn("**1 commit** · **1 active day**", new["README.md"])
            self.assertEqual(new["README.md"].count("<!-- org-activity:"), 1)

    def test_marker_contract(self):
        bad = ["", "Existing copy", START, END, END + "\n" + START,
               START + "\n" + START + "\n" + END, START + END,
               START + "\n" + END + "\n<!-- org-activity:malformed -->"]
        for md in bad:
            with self.subTest(md=md), self.assertRaises(ValueError):
                render("standard", profile(md), metrics(), {})

    def test_no_source_metadata(self):
        for bad in [dict(days={}), dict(private=3), dict(repos=0), dict(days={"2027-01-01": 5}),
                    dict(sources={"unrecognized": 12}), dict(projects=["x"])]:
            with self.assertRaises(ValueError):
                render("standard", profile(START + "\n" + END), metrics(**bad), {})

    def test_unknown_graphics(self):
        reference = waves()
        first = render("waves", reference, metrics(), reference)
        for state in [reference.copy(), first]:
            state[CARD] += "<!-- New artwork -->"
            with self.assertRaises(ValueError):
                render("waves", state, metrics(), reference)

    def test_preserve_prose_across_years(self):
        reference = waves()
        first = render("waves", reference, metrics(), reference)
        first["README.md"] = "A new introduction.\n" + first["README.md"]
        self.assertEqual(first, render("waves", first, metrics(as_of="2026-12-31"), {}))
        new = render("waves", first, metrics(as_of="2027-01-02",
                     days={**metrics()["days"], "2027-01-01": 5}), reference)
        self.assertIn("A new introduction.", new["README.md"])
        self.assertIn("18 commits across 3 active days", new["README.md"])
        self.assertIn("September 27, 2026 to January 2, 2027", new["README.md"])

    def test_reject_external_and_active_svg(self):
        for element in ['<image href="https://example.org"/>', '<path onload="go()"/>',
                        '<use href="http://example.org"/>', '<script/>']:
            ref = waves()
            ref[CARD] = ref[CARD].replace("</svg>", element + "</svg>")
            with self.assertRaises(ValueError):
                render("waves", ref, metrics(), ref)

    def test_studio_text_year_change(self):
        live = profile("**9 commits** · **3 repos** · **5 case studies**\n\n"
                       "These GitHub totals include public work from January 1 through December 3, 2026.")
        first = render("studio-text", live, metrics(), {})
        out = render("studio-text", first, metrics(as_of="2027-01-01", month_repos=0, year_repos=0), {})
        self.assertIn("**0 commits** · **0 repos**", out["README.md"])
        self.assertIn("**5 case studies**", out["README.md"])

    def test_research_section(self):
        live = profile("Published result **12 of 16 targets**\n" + START + "\n" + END + "\n")
        first = render("research", live, metrics(), {})
        revised = render("research", first, metrics(days={"2026-12-21": 20}), {})
        self.assertEqual(revised["README.md"].count(START), 1)
        self.assertIn("**20 commits**", revised["README.md"])
        self.assertIn("**12 of 16 targets**", revised["README.md"])

    @unittest.skipUnless(os.getenv("TEST_TEMPLATES"), "Optional test with externally supplied design fixtures")
    def test_external_templates(self):
        for layout, assets in ASSETS.items():
            if layout == "standard":
                continue
            with self.subTest(layout=layout):
                folder = Path(os.environ["TEST_TEMPLATES"]) / layout
                ref = {k: (folder / k).read_text(encoding="utf-8") for k in (*assets, "README.md")}
                if layout == "research" and START not in ref["README.md"]:
                    ref["README.md"] += "\n" + START + "\n" + END + "\n"
                out = render(layout, ref, metrics(), ref)
                self.assertEqual(out, render(layout, out, metrics(), ref))
