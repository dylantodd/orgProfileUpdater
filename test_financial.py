"""Offline tests for the material strip, quarterly bars and language shares."""

from datetime import date
import unittest
import xml.etree.ElementTree as ET

from financial import _bars, _donut, _materials, _mix, _property_numbers, _quarters


class FinancialTests(unittest.TestCase):
    def test_rollover_includes_zero_quarters(self):
        days = {date(2025, 9, 6): 3, date(2025, 12, 2): 11, date(2026, 3, 1): 4,
                date(2026, 5, 24): 5, date(2026, 12, 14): 2}
        periods = _quarters(days, date(2027, 1, 1))
        self.assertEqual([n for _, _, n in periods], [11, 4, 5, 0, 2, 0])
        for small in [False, True]:
            bars = _bars(periods, small)
            self.assertNotIn('id="bar-5"', bars)
            self.assertIn(">2027</text>", bars)
            self.assertIn(">2025</text>", bars)
            days[date(2027, 1, 2)] = 12345
            self.assertIn('id="bar-5"', _bars(_quarters(days, date(2027, 1, 2)), small))
            days.pop(date(2027, 1, 2))

    def test_material_widths(self):
        total, mix = _mix({"languages": {"CSS": 310, "Python": 290, "HTML": 230, "Shell": 170}})
        for small, width in [(False, 1092), (True, 504)]:
            svg = ET.fromstring("<svg>" + _materials(small, total, mix) + "</svg>")
            bars = [g.find("rect") for g in svg if g.get("id", "").startswith("bar-")]
            self.assertEqual(len(bars), 4)
            self.assertAlmostEqual(sum(float(b.get("width")) for b in bars), width)
            self.assertAlmostEqual(float(bars[0].get("width")), width * .31)

    def test_totals_and_labels(self):
        labels = ["Public repositories", "Total commits", "February commits"]
        for small in [False, True]:
            markup = _property_numbers([35, 7901, 4], labels, small)
            root = ET.fromstring("<svg>" + markup + "</svg>")
            self.assertEqual([t.text for t in root.findall(".//title")], ["35", "7901", "4"])

    def test_language_changes(self):
        total, mix = _mix({"languages": {"R&D": 1}})
        svg = _donut(total, mix, True)
        self.assertIn("100.0%", svg)
        self.assertIn("R&amp;D", svg)
        total, mix = _mix({"languages": dict(a=7, b=6, c=5, d=2, e=1)})
        self.assertEqual(mix[-1][0], "Other")
        self.assertEqual(sum(n for _, n, _ in mix), total)
        self.assertAlmostEqual(sum(float(p[:-1]) for _, _, p in mix), 100)
        with self.assertRaises(ValueError):
            _mix({"languages": {}})
