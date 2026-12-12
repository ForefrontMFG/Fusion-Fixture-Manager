import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from fm import softjawmath as sj  # noqa: E402


class TestLevels(unittest.TestCase):
    def test_band_split_at_faces(self):
        self.assertEqual(sj.levels([0.2, 5.0, -1.0], 0.0, 1.0), [0.0, 0.2, 1.0])

    def test_close_levels_merge(self):
        self.assertEqual(sj.levels([0.00001], 0.0, 1.0), [0.0, 1.0])

    def test_samples_inside_each_interval(self):
        s = sj.samples([0.0, 0.2, 1.0])
        self.assertEqual(len(s), 6)
        self.assertTrue(all(0.0 < z < 1.0 for z in s))
        self.assertAlmostEqual(s[1], 0.1)

    def test_boss_bands(self):
        bands = sj.boss_bands([-0.3, -0.1, 0.5], -0.3, 0.0)
        self.assertEqual([round(b, 6) for b, _ in bands], [-0.3, -0.1])
        self.assertTrue(all(b < z < 0.0 for b, zs in bands for z in zs))

    def test_no_boss_band_when_part_sits_on_floor(self):
        self.assertEqual(sj.boss_bands([0.0], 0.0, 0.0), [])


class TestClearance(unittest.TestCase):
    def test_line_to_line(self):
        self.assertEqual(sj.shifts(0, 0), [(0.0, 0.0)])

    def test_along_only(self):
        self.assertEqual(sorted(sj.shifts(0.1, 0)), [(-0.1, 0.0), (0.0, 0.0), (0.1, 0.0)])

    def test_both(self):
        self.assertEqual(len(sj.shifts(0.1, 0.05)), 9)


class TestRelief(unittest.TestCase):
    def test_matches_drilled_relief_sketch(self):
        # Pocket corner at (-25, 0) mm, part inside toward +X/+Y; 1/4" end mill, 0.25 mm overlap.
        (c, r) = sj.relief((-2.5, 0.0), (-1, 0), (0, -1), 0.635, overlap_cm=0.025)
        self.assertAlmostEqual(c[0] * 10, -23.456, places=2)
        self.assertAlmostEqual(c[1] * 10, 1.544, places=2)
        self.assertAlmostEqual(2 * r * 10, 4.867, places=2)
        # Passes 0.25 mm past the tip and 0.25 mm past the mill's tangent point on each wall.
        self.assertAlmostEqual(math.hypot(c[0] + 2.5 + 0.025 / math.sqrt(2), c[1] + 0.025 / math.sqrt(2)), r)
        self.assertAlmostEqual(math.hypot(c[0] + 2.5, c[1] - 0.3425), r)

    def test_no_overlap_touches_tip(self):
        (c, r) = sj.relief((0.0, 0.0), (1, 0), (0, 1), 0.635, overlap_cm=0.0)
        self.assertAlmostEqual(math.hypot(c[0], c[1]), r)

    def test_corner_moves_with_clearance(self):
        (c0, _) = sj.relief((1.0, 1.0), (1, 0), (0, 1), 0.635)
        (c, _) = sj.relief((1.0, 1.0), (1, 0), (0, 1), 0.635, along=0.1, closing=0.0)
        self.assertAlmostEqual(c[0] - c0[0], 0.1)
        self.assertAlmostEqual(c[1] - c0[1], 0.0)

    def test_square_diameter(self):
        self.assertAlmostEqual(sj.relief_diameter_square(0.635, 0.025) * 10, 4.867, places=2)

    def test_smooth_corner_has_none(self):
        self.assertIsNone(sj.relief((0, 0), (1, 0), (math.cos(0.01), math.sin(0.01)), 0.635))

    def test_no_tool(self):
        self.assertIsNone(sj.relief((0, 0), (1, 0), (0, 1), 0.0))

    def test_dedupe(self):
        self.assertEqual(len(sj.dedupe([((0, 0), 0.3), ((0, 0.00001), 0.3), ((1, 0), 0.3)])), 2)


class TestRule(unittest.TestCase):
    def test_defaults(self):
        r = sj.rule_from(None)
        self.assertAlmostEqual(r['tool_cm'], 0.635)
        self.assertAlmostEqual(r['clear_along_cm'], 0.1)
        self.assertEqual(r['clear_closing_cm'], 0.0)

    def test_saved_override(self):
        self.assertAlmostEqual(sj.rule_from({'tool_cm': 0.6, 'junk': 1})['tool_cm'], 0.6)

    def test_check(self):
        r = sj.rule_from({'grip_cm': 2.0})
        self.assertTrue(sj.check(r, jaw_top=0.0, part_hi=-3.0))
        self.assertEqual(sj.check(sj.rule_from(None), 0.0, 1.0), [])


class RuleFromTest(unittest.TestCase):
    def test_bad_saved_values_fall_back(self):
        r = sj.rule_from({'boss': 'false', 'tool_cm': '', 'grip_cm': -1, 'overlap_cm': '0.03'})
        self.assertIs(r['boss'], False)
        self.assertEqual(r['tool_cm'], sj.DEFAULTS['tool_cm'])
        self.assertEqual(r['grip_cm'], sj.DEFAULTS['grip_cm'])
        self.assertAlmostEqual(r['overlap_cm'], 0.03)


if __name__ == '__main__':
    unittest.main()
