import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from fm import jawmath as jm  # noqa: E402
from fm import rigmath as rm  # noqa: E402

UP = (0.0, 0.0, 1.0)
X = (1.0, 0.0, 0.0)


def holes(cx, cy, side_mm, z=0.0):
    h = side_mm / 20.0
    return [(cx + sx * h, cy + sy * h, z) for sx in (-1, 1) for sy in (-1, 1)]


def close(a, b, places=6):
    return all(round(x - y, places) == 0 for x, y in zip(a, b))


class RigMathTest(unittest.TestCase):
    def test_x_axis_is_made_square_to_up(self):
        x = rm.x_axis((1.0, 0.0, 0.5), UP)
        self.assertTrue(close(x, (1.0, 0.0, 0.0)))
        with self.assertRaises(rm.RigError):
            rm.x_axis((0.0, 0.0, 2.0), UP)

    def test_squares_finds_each_pattern_once(self):
        pts = holes(0, 0, 96) + holes(0, 0, 52) + holes(20, 0, 52)
        found = sorted((p, tuple(round(v, 4) for v in c)) for p, c in rm.squares(pts, UP))
        self.assertEqual(found, [('52', (0.0, 0.0, 0.0)), ('52', (20.0, 0.0, 0.0)), ('96', (0.0, 0.0, 0.0))])
        # Three holes, or a rectangle, are not a pattern.
        self.assertEqual(rm.squares(holes(0, 0, 96)[:3], UP), [])
        self.assertEqual(rm.squares([(0, 0, 0), (9.6, 0, 0), (0, 5.2, 0), (9.6, 5.2, 0)], UP), [])

    def test_position_names(self):
        names = rm.position_names([(-20, 0, 0), (0, 0, 0), (20, 0, 0), (-20, 0.1, 0), (0, 15, 0)], (0, 0, 0), X, UP)
        self.assertEqual(names, ['Left', 'Center', 'Right', 'Left2', 'Back'])

    def test_plate(self):
        picks = {'up': UP, 'x': X, 'mount': (0, 0, -3.0), 'wcs': (0, 0, 2.0),
                 'receivers': holes(-15, 0, 96, z=1.9) + holes(15, 0, 96, z=1.9) + holes(0, 0, 52, z=1.9)}
        plan = rm.plan(jm.KIND_PLATE, picks)
        self.assertEqual(sorted(plan), ['FM_PlateMount', 'FM_WCS', 'FM_ZP_Center_52', 'FM_ZP_Left_96', 'FM_ZP_Right_96'])
        # Receivers are put on the top face, whatever height the hole edges were picked at.
        self.assertTrue(close(plan['FM_ZP_Left_96'][0], (-15, 0, 2.0)))
        self.assertEqual(jm.plate_positions(list(plan)), {'Center': {'52': 'FM_ZP_Center_52'},
                                                          'Left': {'96': 'FM_ZP_Left_96'},
                                                          'Right': {'96': 'FM_ZP_Right_96'}})
        self.assertEqual(jm.validate(jm.KIND_PLATE, list(plan)), [])

    def test_vise_seats_point_at_the_center(self):
        picks = {'up': UP, 'x': X, 'center': (0, 0, 5.0), 'seat1': (-4.0, 0, 5.0), 'seat2': (4.0, 0, 5.0),
                 'studs': holes(0, 0, 96, z=0.0)}
        plan = rm.plan(jm.KIND_VISE, picks)
        self.assertTrue(close(plan['FM_JawSeat_A1'][1], (1, 0, 0)))
        self.assertTrue(close(plan['FM_JawSeat_A2'][1], (-1, 0, 0)))
        self.assertIn('FM_ZP_96', plan)
        self.assertEqual(jm.validate(jm.KIND_VISE, list(plan)), [])

    def test_chuck(self):
        picks = {'up': UP, 'x': X, 'center': (0, 0, 8.0), 'seat1': (0, 6.0, 8.0)}
        plan = rm.plan(jm.KIND_CHUCK, picks)
        self.assertTrue(close(plan['FM_JawSeat_A1'][1], (0, -1, 0)))
        self.assertEqual(jm.validate(jm.KIND_CHUCK, list(plan)), [])

    def test_jaw_on_a_y_up_model(self):
        # A vendor model drawn Y-up: up is +Y, the jaw faces +Z.
        up = (0.0, 1.0, 0.0)
        picks = {'up': up, 'x': (1.0, 0.0, 0.0), 'bolt': (0, 0, 0), 'grip': (0, 2.5, 1.8),
                 'grip_rev': (0, 2.5, -1.8), 'grip2': (0, 1.5, 1.0)}
        plan = rm.plan(jm.KIND_HARD_JAW, picks)
        self.assertTrue(close(plan['FM_Bolt'][1], (0, 0, 1)))
        self.assertTrue(close(plan['FM_Grip'][2], up))
        self.assertIn('FM_GripRev', plan)
        self.assertIn('FM_Grip2', plan)
        self.assertEqual(jm.validate(jm.KIND_HARD_JAW, list(plan)), [])

    def test_missing_pick_says_what(self):
        with self.assertRaises(rm.RigError) as cm:
            rm.plan(jm.KIND_HARD_JAW, {'up': UP, 'x': X, 'bolt': (0, 0, 0)})
        self.assertIn('clamping edge', str(cm.exception))
        with self.assertRaises(rm.RigError):
            rm.plan(jm.KIND_PLATE, {'up': UP, 'x': X, 'mount': (0, 0, 0), 'wcs': (0, 0, 1), 'receivers': [(0, 0, 1)]})

    def test_hole_mouth_is_the_seating_face(self):
        # A stud hole: counterbore floor at -54, underside at -60, a neighbour's rim off the axis.
        rims = [(2.6, 2.6, -5.4), (2.6, 2.6, -6.0), (-2.6, 2.6, -6.5)]
        down = (0.0, 0.0, -1.0)
        for z in (-5.663, -5.4, -6.0):           # wall middle, inner edge, outer edge
            self.assertEqual(rm.hole_mouth((2.6, 2.6, z), rims, down), (2.6, 2.6, -6.0))
        self.assertEqual(rm.hole_mouth((2.6, 2.6, 0.0), rims, UP), (2.6, 2.6, -5.4))
        self.assertIsNone(rm.hole_mouth((0.0, 0.0, 0.0), rims, down))


    # DTS-8: top at 0, 8 mm throat, 60 deg flanks facing down and in, pin hole at (5, 0).
    TOP = [(-1.5, -1.5, 0.0), (1.5, -1.5, 0.0), (1.5, 1.5, 0.0), (-1.5, 1.5, 0.0)]
    S, C = math.sin(math.radians(60)), math.cos(math.radians(60))
    FLANKS = [((0.0, 0.4 + 0.1 / math.tan(math.radians(60)), -0.1), (0.0, -S, -C)),
              ((0.3, -0.4 - 0.2 / math.tan(math.radians(60)), -0.2), (0.0, S, -C))]

    def test_dovetail_is_measured(self):
        for flanks in (self.FLANKS, self.FLANKS[::-1]):
            m = rm.dovetail(UP, self.TOP, flanks, (0.5, 0.0, -0.5), (0.0, 0.0, -6.0))
            self.assertAlmostEqual(m['width_mm'], 8.0)
            self.assertAlmostEqual(m['land_mm'], 30.0)
            self.assertAlmostEqual(m['pin_offset_mm'], 5.0)
            self.assertAlmostEqual(m['angle_deg'], 60.0)
            self.assertTrue(close(m['mount'], (0.0, 0.0, 0.0)))
            self.assertTrue(close(m['x'], X))
            self.assertEqual(m['notes'], [])

    def test_dovetail_x_points_at_the_pin(self):
        m = rm.dovetail(UP, self.TOP, self.FLANKS, (-0.5, 0.0, -0.5))
        self.assertTrue(close(m['x'], (-1.0, 0.0, 0.0)))
        self.assertAlmostEqual(m['pin_offset_mm'], 5.0)
        self.assertIsNone(rm.dovetail(UP, self.TOP, self.FLANKS)['pin_offset_mm'])
        # Past the slot's closed end only on one side.
        self.assertTrue(rm.dovetail(UP, self.TOP, self.FLANKS, (0.5, -0.2, 0.0))['notes'])
        self.assertFalse(rm.dovetail(UP, self.TOP, self.FLANKS, (0.5, 0.2, 0.0))['notes'])

    def test_dovetail_off_center_is_noted(self):
        self.assertTrue(rm.dovetail(UP, self.TOP, self.FLANKS, None, (0.0, 0.1, -6.0))['notes'])

    def test_dovetail_wrong_faces(self):
        same = [self.FLANKS[0], self.FLANKS[0]]
        wall = [self.FLANKS[0], ((0.0, -0.4, 0.0), (0.0, 1.0, 0.0))]
        for bad in (self.FLANKS[:1], same, wall):
            with self.assertRaises(rm.RigError):
                rm.dovetail(UP, self.TOP, bad)

    def test_dovetail_on_a_y_up_model(self):
        turn = lambda p: (p[0], p[2], -p[1])     # Z up -> Y up
        m = rm.dovetail((0.0, 1.0, 0.0), [turn(p) for p in self.TOP],
                        [(turn(p), turn(n)) for p, n in self.FLANKS], turn((0.5, 0.0, -0.5)))
        self.assertAlmostEqual(m['width_mm'], 8.0)
        self.assertAlmostEqual(m['pin_offset_mm'], 5.0)


if __name__ == '__main__':
    unittest.main()
