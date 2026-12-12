import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from fm import studmath as st  # noqa: E402


def r(p):
    return tuple(round(c, 6) + 0.0 for c in p)


class StudMathTest(unittest.TestCase):
    def test_defaults_are_the_shop_spec(self):
        s52, s96 = st.spec_from({}, '52'), st.spec_from({}, '96')
        self.assertEqual((s52['thread'], s52['cbore_dia'], s52['thread_depth'], s52['hole_depth']),
                         ('M8x1.25', 12.025, 18.0, 20.0))
        self.assertEqual((s96['thread'], s96['cbore_dia'], s96['thread_depth'], s96['hole_depth']),
                         ('M10x1.5', 16.025, 22.0, 24.0))
        self.assertEqual((s52['thread_chamfer_dia'], s96['thread_chamfer_dia']), (8.5, 10.5))
        for s in (s52, s96):
            self.assertEqual((s['cbore_depth'], s['chamfer'], s['tip_angle']), (6.0, 0.7, 140.0))
            self.assertEqual(st.check(s), [])

    def test_saved_values_override_and_bad_ones_fall_back(self):
        s = st.spec_from({'52': {'chamfer': 0.5, 'hole_depth': -1, 'thread': ' ', 'junk': 3}}, '52')
        self.assertEqual((s['chamfer'], s['hole_depth'], s['thread']), (0.5, 20.0, 'M8x1.25'))

    def test_check_finds_problems(self):
        s = st.spec_from({}, '52')
        self.assertTrue(st.check(dict(s, thread_depth=25.0)))
        self.assertTrue(st.check(dict(s, cbore_dia=6.0)))
        self.assertTrue(st.check(dict(s, hole_depth=5.0)))
        self.assertTrue(st.check(dict(s, thread_chamfer_dia=6.0)))
        self.assertEqual(st.check(dict(s, thread_chamfer_dia=0.0)), [])

    def test_corners_on_a_downward_face(self):
        pts = [r(p) for p in st.corners((1.0, 2.0, 0.0), (0, 0, -1), (1, 0, 0), '52')]
        self.assertEqual(len(set(pts)), 4)
        self.assertEqual(sorted({p[0] for p in pts}), [-1.6, 3.6])
        self.assertEqual(sorted({p[1] for p in pts}), [-0.6, 4.6])
        self.assertTrue(all(p[2] == 0.0 for p in pts))

    def test_corners_follow_a_turned_edge(self):
        pts = [r(p) for p in st.corners((0, 0, 0), (0, 0, 1), (1, 1, 0), '96')]
        # A 96 mm square turned 45 deg: corners on the axes at half the diagonal.
        self.assertEqual(sorted(abs(c) for p in pts for c in p[:2] if abs(c) > 1e-9),
                         [round(4.8 * 2 ** 0.5, 6)] * 4)

    def test_turn(self):
        self.assertEqual(r(st.turn((1, 0, 0), (0, 0, 1), 90)), (0.0, 1.0, 0.0))
        self.assertEqual(r(st.turn((1, 0, 0), (0, 0, -1), 90)), (0.0, -1.0, 0.0))
        x = st.turn((1, 0, 0), (0, 0, 1), 45)
        pts = [r(p) for p in st.corners((0, 0, 0), (0, 0, 1), x, '52')]
        self.assertEqual(sorted(abs(c) for p in pts for c in p[:2] if abs(c) > 1e-9),
                         [round(2.6 * 2 ** 0.5, 6)] * 4)

    def test_origin_frame_points_into_the_part(self):
        o, x, z = st.origin_frame((0, 0, 0), (0, 0, -1), (1, 0, 0))
        self.assertEqual((r(x), r(z)), ((1.0, 0.0, 0.0), (0.0, 0.0, 1.0)))

    def test_unknown_pattern(self):
        with self.assertRaises(st.StudError):
            st.corners((0, 0, 0), (0, 0, 1), (1, 0, 0), '40')


if __name__ == '__main__':
    unittest.main()
