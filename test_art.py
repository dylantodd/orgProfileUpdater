"""Use synthetic contact sheet scenes and verify adaptive layout constraints."""

import re
import unittest
import xml.etree.ElementTree as ET

from art import _contact_sheet, _dot_rows, render


def scenes():
    cells = "\n".join(
        f'<g class="print" transform="translate(0 0)"><rect fill="url(#sky{i})"/></g>'
        for i in range(51)
    )
    return f"""<svg xmlns="http://www.w3.org/2000/svg">
<title id="title">Example studio development, May 2021 to June 6, 2026</title>
<desc id="desc">Frames</desc>
<defs></defs>
<text>May + Jun 2026</text>
<text class="count">3</text><text class="count">51</text><text class="count gold">13</text>
{cells}
</svg>"""


class StudioTests(unittest.TestCase):
    def test_more_languages(self):
        data = [("Python", 119), ("CSS", 99), ("C++", 19), ("R", 3)]
        for mobile, step in [(False, 9), (True, 13)]:
            rows, height = _dot_rows(data, mobile)
            svg = ET.fromstring(f"<svg>{rows}</svg>")
            lengths = [int(p.get("d").split("h")[-1]) for p in svg.findall('.//*[@class="dots"]')]
            self.assertEqual(sum(length // step + 1 for length in lengths), sum(n for _, n in data))
            self.assertTrue(all(length <= 27 * step + 1 for length in lengths))
            self.assertTrue(all(int(el.get("y")) < height - 24
                                for el in svg.findall('.//*[@class="language"]')))

    def test_new_year_and_long_history(self):
        key = "assets/contact-sheet.svg"
        files = {"README.md": "Intro.\n![Prints](./assets/contact-sheet.svg)\n", key: scenes()}
        for total in (13, 52, 65, 226, 1024):
            stats = dict(as_of="2027-01-12", repos=3, public=1, private=2, month_repos=1,
                         days={"2021-09-05": total - 3, "2026-12-07": 2, "2027-01-12": 1})
            new = render("contact-sheet", files, stats, files)
            self.assertIn("December 2026 and January 2027", new["README.md"])
            self.assertTrue(new["README.md"].startswith("Intro.\n"))
            root = ET.fromstring(new[key])
            cells = root.findall('.//*[@class="print"]')
            self.assertEqual(len(cells), total)
            refs = {el.get("id") for el in root.iter() if el.get("id")}
            gold = 0
            for cell in cells:
                link = cell[0].get("{http://www.w3.org/1999/xlink}href")
                if link:
                    self.assertIn(link[1:], refs)
                    scene = int(link.split("scene")[-1])
                else:
                    scene = int(re.search(r"sky(\d+)", cell[0].get("fill"))[1])
                gold += scene >= 38
                coords = list(map(float, re.findall(r"[\d.]+", cell.get("transform"))))
                x, y = coords[:2]
                scale = coords[2] if len(coords) > 2 else 1
                self.assertTrue(51.9 <= x <= 1508.1 - 80 * scale and 223.9 <= y <= 468.1 - 76 * scale)
            self.assertEqual(gold, 3)
            self.assertIn(f">{total}</text>", new[key])
            self.assertEqual(new, render("contact-sheet", new, stats, files))

    def test_off_season(self):
        self.assertNotIn("url(#sky38)", _contact_sheet(scenes(), 12, 0))
        with self.assertRaises(ValueError):
            _contact_sheet("<svg/>", 10, 1)
