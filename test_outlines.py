"""Exercise the ticket counters and marker geometry without font installation."""

import unittest
from xml.etree import ElementTree as ET

from outlines import CARD, _events_values, _hexagon, _records_count, render


class OutlineTests(unittest.TestCase):
    def test_markers_never_overlap(self):
        for n in [0, 1, 2, 6, 24, 25, 48, 49, 123456]:
            shapes, _ = _hexagon(n)
            dots = ET.fromstring("<g>" + shapes + "</g>")
            self.assertLessEqual(len(dots), 48)
            points = [(p.get("cx"), p.get("cy")) for p in dots[::2]]
            self.assertEqual(len(set(points)), len(points))
            if n <= 24:
                self.assertEqual(len(dots), n * 2)

    def test_count_preserves_label(self):
        example = '<path transform="translate(897.22 228)" fill="#101719" d="M0 0ZM1 1ZM2 2Z"/>'
        self.assertIn("M1 1Z", _records_count(example, 1))
        self.assertNotIn("M2 2Z", _records_count(example, 1))
        self.assertIn("M2 2Z", _records_count(example, 4))

    def test_ticket_counts(self):
        pair = ('<g transform="translate(50 66)"></g>'
                '<g transform="translate(100 95)"><title>4</title></g>')
        out = _events_values(pair * 3, [27, 54, 4])
        root = ET.fromstring("<svg>" + out + "</svg>")
        self.assertEqual([t.text for t in root.findall(".//title")], ["27", "54", "4"])

    def test_reject_drift(self):
        for layout in ("events", "records"):
            files = {"README.md": "![Custom](./assets/new.svg)", CARD: "<svg/>"}
            stats = dict(as_of="2026-01-01", days={"2025-12-31": 1}, private=1, public=1, repos=2, merged=0)
            with self.assertRaises(ValueError):
                render(layout, files, stats, files)
