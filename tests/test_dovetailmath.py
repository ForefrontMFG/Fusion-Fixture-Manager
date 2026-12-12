import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from fm import dovetailmath as dm  # noqa: E402

RULE = {'side_cm': 0.1, 'top_cm': 0.05, 'bottom_cm': 0.635, 'round_cm': 0.3175}
DIMS = {'height': 0.25, 'facing': 0.05, 'gap': 0.3}


class DovetailMathTest(unittest.TestCase):
    def test_height_rounds_up_into_the_op1_facing(self):
        # 20 x 10 x 25 mm part; needs 0.5 + 25 + 3 + 2.5 + 0.5 = 31.5 mm -> 31.75 (1.25")
        r = dm.size((-1.0, -0.5, 0.0), (1.0, 0.5, 2.5), RULE, DIMS)
        self.assertAlmostEqual(r.size[2], 3.175)
        self.assertAlmostEqual(r.lift, 0.05)                 # OP2 top facing stays 0.5 mm
        self.assertAlmostEqual(r.inset, 3.175 - 0.05 - 2.5 - 0.3)  # 0.325 = 2.5 + 0.5 + 0.25 extra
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

    def test_param_names(self):
        self.assertEqual(len(set(dm.NAMES)), len(dm.NAMES))
        for _, name, _ in dm.FIXTURE_KEYS:
            self.assertIn(name, dm.NAMES)


if __name__ == '__main__':
    unittest.main()
