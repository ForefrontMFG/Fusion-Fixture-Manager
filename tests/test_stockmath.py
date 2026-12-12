import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from fm import stockmath as sm  # noqa: E402

EXACT = {'side_cm': 0.1, 'top_cm': 0.05, 'bottom_cm': 0.635, 'round_cm': 0.0}
EIGHTH = dict(EXACT, round_cm=0.3175)


def r(v):
    return tuple(round(x, 6) for x in v)


class StockMathTest(unittest.TestCase):
    def test_exact(self):
        # 76.2 x 50.8 x 25.4 mm part, sitting 3 mm above the stock bottom now.
        out = sm.size((-3.81, -2.54, 0.3), (3.81, 2.54, 2.84), EXACT)
        self.assertEqual(r(out.size), (7.82, 5.28, 3.225))
        self.assertAlmostEqual(out.top, 0.05)
        self.assertAlmostEqual(out.lift, 0.635)
        self.assertTrue(out.lift_changed)
        self.assertAlmostEqual(out.side_min, 0.1)

    def test_eighth_inch_rounding_goes_under_the_part(self):
        # 2 + 0.2 = 2.2 cm -> 2.2225 (7/8"). Z: 2.54 + 0.05 + 0.635 = 3.225 -> 3.4925 (1 3/8").
        out = sm.size((-1.0, -1.0, 0.0), (1.0, 1.0, 2.54), EIGHTH)
        self.assertEqual(r(out.size), (2.2225, 2.2225, 3.4925))
        self.assertAlmostEqual(out.top, 0.05)                 # facing stays as set
        self.assertAlmostEqual(out.lift, 3.4925 - 2.54 - 0.05)  # 0.9025: bottom + rounding

    def test_keep_lift(self):
        out = sm.size((-1.0, -1.0, 0.5), (1.0, 1.0, 2.0), EIGHTH, keep_lift=True)
        self.assertEqual(r(out.size), (2.2225, 2.2225, 2.2225))
        self.assertAlmostEqual(out.top, 0.2225)               # Z extra on top instead
        self.assertAlmostEqual(out.lift, 0.5)
        self.assertFalse(out.lift_changed)
        with self.assertRaises(sm.StockError):
            sm.size((-1, -1, -0.2), (1, 1, 1), EXACT, keep_lift=True)   # below the stock bottom

    def test_off_center_part_keeps_the_side_allowance(self):
        out = sm.size((-1.0, -1.0, 0.5), (3.0, 1.0, 2.0), EXACT)
        self.assertEqual(r(out.size[:2]), (6.2, 2.2))   # 2 * 3.0 + 0.2: the far side decides
        self.assertAlmostEqual(out.side_min, 0.1)

    def test_round_bar(self):
        out = sm.size((-3.0, -4.0, 0.5), (3.0, 4.0, 2.0), EXACT, shape=sm.SHAPE_ROUND)
        self.assertEqual(r(out.size[:2]), (10.2, 10.2))   # corner at 5.0 from the axis
        self.assertAlmostEqual(out.side_min, 0.1)

    def test_under_for_future_workholding(self):
        self.assertFalse(sm.size((-1, -1, 0), (1, 1, 1), EXACT, under=0.8).lift_ok)
        self.assertTrue(sm.size((-1, -1, 0), (1, 1, 1), EXACT, under=0.5).lift_ok)
        self.assertTrue(sm.size((-1, -1, 0), (1, 1, 1), EXACT).lift_ok)

    def test_flat_part(self):
        with self.assertRaises(sm.StockError):
            sm.size((0, 0, 0), (0, 1, 1), EXACT)

    def test_rule_from(self):
        self.assertEqual(sm.rule_from(None), sm.DEFAULT_RULE)
        # A rule saved before "bottom" existed picks up the default.
        self.assertEqual(sm.rule_from({'side_cm': -1, 'top_cm': '0.2', 'round_cm': 0}),
                         {'side_cm': 0.1, 'top_cm': 0.2, 'bottom_cm': 0.635, 'round_cm': 0.0})

    def test_describe(self):
        fmt = lambda cm: '{:g} mm'.format(round(cm * 10, 3))
        lines = sm.describe(sm.size((-1, -1, 0), (1, 1, 1), EXACT, under=0.8), fmt)
        self.assertEqual(lines[0], 'Stock: 22 mm x 22 mm x 16.85 mm')
        self.assertEqual(lines[2], 'PartLift: set to 6.35 mm')
        self.assertIn('at least 8 mm', lines[3])


class RoundRadiusTest(unittest.TestCase):
    def test_measured_radius_beats_box_corner(self):
        rule = {'side_cm': 0.1, 'top_cm': 0.05, 'bottom_cm': 0.635, 'round_cm': 0.3175}
        lo, hi = (-5.0, -5.0, 0.895), (5.0, 5.0, 4.395)
        boxy = sm.size(lo, hi, rule, sm.SHAPE_ROUND)
        real = sm.size(lo, hi, rule, sm.SHAPE_ROUND, radius=5.0)
        self.assertAlmostEqual(boxy.size[0], 14.605)   # the old 146.05 mm
        self.assertAlmostEqual(real.size[0], 10.4775)  # 4 1/8"
        self.assertAlmostEqual(real.side_min, 0.23875)


if __name__ == '__main__':
    unittest.main()
