import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from fm import dovetailmath as dm  # noqa: E402

RULE = {'side_cm': 0.1, 'top_cm': 0.05, 'bottom_cm': 0.635, 'round_cm': 0.3175}
DIMS = {'height': 0.25, 'facing': 0.05, 'gap': 0.3}


class DovetailMathTest(unittest.TestCase):
    def test_height_rounds_up_into_the_gap(self):
        # 20 x 10 x 25 mm part; needs 0.5 + 25 + 3 + 2.5 + 0.5 = 31.5 mm -> 31.75 (1.25")
        r = dm.size((-1.0, -0.5, 0.0), (1.0, 0.5, 2.5), RULE, DIMS)
        self.assertAlmostEqual(r.size[2], 3.175)
        self.assertAlmostEqual(r.lift, 0.05)                 # OP2 top facing stays 0.5 mm
        self.assertAlmostEqual(r.inset, 0.30)                # dovetail 2.5 + facing 0.5, no extra
        self.assertAlmostEqual(r.gap, 0.325)                 # 3 mm asked + 0.25 rounding extra
        self.assertAlmostEqual(r.size[0], 2.2225)             # 22 mm -> 7/8"
        self.assertAlmostEqual(r.size[1], 1.27)               # 12 mm -> 1/2"

    def test_stock_y_covers_the_land(self):
        r = dm.size((-1.0, -0.5, 0.0), (1.0, 0.5, 2.5), RULE, dict(DIMS, land=2.4))
        self.assertAlmostEqual(r.size[1], 2.8575)            # 24 + 2 mm -> 1 1/8"

    def test_lift_changed(self):
        r = dm.size((-1.0, -0.5, 0.05), (1.0, 0.5, 2.55), RULE, DIMS)
        self.assertFalse(r.lift_changed)
        r = dm.size((-1.0, -0.5, 0.7), (1.0, 0.5, 3.2), RULE, DIMS)
        self.assertTrue(r.lift_changed)

    def test_defaults_pass_the_check(self):
        v = {'DovetailWidth': 0.8, 'DovetailHeight': 0.25, 'DovetailAngle': math.radians(60), 'DovetailTop': 1.05,
             'DovetailLand': 2.4, 'DovetailRelief': 0.025, 'DovetailToolRadius': 0.025, 'DovetailFacing': 0.05,
             'DovetailGap': 0.3, 'DovetailPinDia': 0.4025, 'DovetailPinOffset': 0.5, 'DovetailSlotEnd': 0.075,
             'DovetailShift': 0.0,
             'DovetailFlareDepth': 0.15, 'DovetailFlareAngle': math.radians(60), 'DovetailSlotRadius': 0.1}
        self.assertEqual(dm.check(4.445, 4.445, v), [])
        self.assertTrue(dm.check(4.445, 2.0, v))                       # land wider than the stock
        self.assertTrue(dm.check(4.445, 4.445, dict(v, DovetailShift=2.0)))  # slot off the end
        self.assertTrue(dm.check(4.445, 4.445, dict(v, DovetailTop=1.5)))    # flanks too high

    def test_throat_matches_parametric_stock_prep(self):
        # 8 mm throat, 60 deg, 0.25 mm cutter: wall at y = 4.183, arc from z = 0.25 to the flank at
        # (4.217, 0.375) above the land, centre (4.433, 0.25) - as drawn in Parametric Stock Prep.
        a = math.radians(60)
        out, up, wall = dm.throat(0.025, a)
        self.assertAlmostEqual(0.4 + out, 0.41830, places=4)
        self.assertAlmostEqual(wall, 0.025)
        self.assertAlmostEqual(up, 2 * 0.025 / (1 + math.tan(a / 2)))
        self.assertGreater(up, wall)                                   # the arc ends on the wall
        cy, cz = 0.4 + out + 0.025, 0.025                              # arc centre
        self.assertAlmostEqual(math.hypot(cy - 0.42170, cz - 0.0375), 0.025, places=3)
        self.assertEqual(dm.throat(0.0, a), (0.0, 0.0, 0.0))

    def test_check_radius_and_angle(self):
        v = {'DovetailWidth': 0.8, 'DovetailHeight': 0.25, 'DovetailAngle': math.radians(60), 'DovetailTop': 1.05,
             'DovetailLand': 2.4, 'DovetailRelief': 0.025, 'DovetailToolRadius': 0.025, 'DovetailFacing': 0.05,
             'DovetailGap': 0.3, 'DovetailPinDia': 0.4025, 'DovetailPinOffset': 0.5, 'DovetailSlotEnd': 0.075,
             'DovetailShift': 0.0,
             'DovetailFlareDepth': 0.15, 'DovetailFlareAngle': math.radians(60), 'DovetailSlotRadius': 0.1}
        self.assertTrue(dm.check(4.445, 4.445, dict(v, DovetailToolRadius=0.2)))   # radius past the flank
        self.assertTrue(dm.check(4.445, 4.445, dict(v, DovetailAngle=math.radians(90))))

    def test_round_bar_is_sized_to_the_part_not_the_land(self):
        lo, hi = (-0.5, -0.5, 0.0), (0.5, 0.5, 2.5)
        r = dm.size(lo, hi, RULE, dict(DIMS, land=3.0), round_bar=True, radius=0.6)
        self.assertEqual(r.size[0], r.size[1])
        self.assertAlmostEqual(r.size[0], 1.5875)             # 12 + 2 mm -> 5/8"
        self.assertTrue(r.round_bar)
        box = dm.size(lo, hi, RULE, dict(DIMS, land=3.0))
        self.assertAlmostEqual(r.size[2], box.size[2])        # heights don't depend on the shape
        self.assertAlmostEqual(r.inset, box.inset)
        self.assertIn('diameter', dm.describe(r, str)[1])

    def test_check_round_bar(self):
        v = {'DovetailWidth': 0.8, 'DovetailHeight': 0.25, 'DovetailAngle': math.radians(60), 'DovetailTop': 1.05,
             'DovetailLand': 3.0, 'DovetailRelief': 0.025, 'DovetailToolRadius': 0.025, 'DovetailFacing': 0.05,
             'DovetailGap': 0.3, 'DovetailPinDia': 0.4025, 'DovetailPinOffset': 0.5, 'DovetailSlotEnd': 0.075,
             'DovetailShift': 0.0,
             'DovetailFlareDepth': 0.15, 'DovetailFlareAngle': math.radians(60), 'DovetailSlotRadius': 0.1}
        self.assertEqual(dm.check(2.8575, 2.8575, v, True), [])   # 1 1/8" bar, 30 mm land
        self.assertTrue(dm.check(2.8575, 2.8575, v))              # a block that narrow can't have it
        self.assertTrue(dm.check(1.0, 1.0, v, True))              # bar thinner than the dovetail
        self.assertTrue(dm.check(1.405, 1.405, v, True))          # slot's end corner is off the bar

    def test_register_starts_from_the_newer_sizes(self):
        rigged = {'width_mm': 8.0, 'height_mm': 2.5, 'land_mm': 30.0, 'pin_offset_mm': 5.0, 'rigged': '2026-12-18T19:00:00'}
        old = {'updated': '2026-12-18T18:00:00', 'dovetail': {'width_mm': 12.0}}
        new = {'updated': '2026-12-18T20:00:00', 'dovetail': {'width_mm': 8.1}}
        self.assertEqual(dm.register_defaults(rigged, old)['width_mm'], 8.0)
        self.assertNotIn('rigged', dm.register_defaults(rigged, old))
        self.assertEqual(dm.register_defaults(rigged, new), {'width_mm': 8.1})
        self.assertEqual(dm.register_defaults(rigged, {'updated': new['updated']})['land_mm'], 30.0)
        self.assertEqual(dm.register_defaults(None, {}), {})

    def test_register_starts_on_the_dovetail_type(self):
        rigged = {'width_mm': 8.0, 'rigged': '2026-12-18T19:00:00'}
        before, after = {'updated': '2026-12-18T18:00:00'}, {'updated': '2026-12-18T20:00:00'}
        self.assertTrue(dm.is_dovetail_fixture(rigged, {}))
        self.assertTrue(dm.is_dovetail_fixture(rigged, before))
        self.assertFalse(dm.is_dovetail_fixture(rigged, after))      # registered as a plain fixture since
        self.assertTrue(dm.is_dovetail_fixture(None, dict(after, dovetail={'width_mm': 8.0})))
        self.assertFalse(dm.is_dovetail_fixture(None, {}))

    def test_param_names(self):
        self.assertEqual(len(set(dm.NAMES)), len(dm.NAMES))
        for _, name, _ in dm.FIXTURE_KEYS:
            self.assertIn(name, dm.NAMES)


if __name__ == '__main__':
    unittest.main()
