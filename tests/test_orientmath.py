import math
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), '..'))

from fm import orientmath as om  # noqa: E402

X, Y, Z = (1.0, 0.0, 0.0), (0.0, 1.0, 0.0), (0.0, 0.0, 1.0)


def r(frame):
    return tuple(tuple(round(c, 6) + 0.0 for c in v) for v in frame)


class OrientMathTest(unittest.TestCase):
    def test_bottom_face_down_keeps_the_part_as_drawn(self):
        self.assertEqual(r(om.axes((0, 0, -1), X, om.SITS_DOWN)), (X, Y, Z))
        self.assertEqual(r(om.axes((0, 0, 1), X, om.FACES_UP)), (X, Y, Z))

    def test_side_face_down(self):
        # The part's -Y side sits on the jaws: its +Y points up; X stays along X.
        x, y, z = r(om.axes((0, -1, 0), X, om.SITS_DOWN))
        self.assertEqual((x, z), (X, Y))
        self.assertEqual(y, (0.0, 0.0, -1.0))

    def test_edge_that_leans_is_flattened(self):
        x, _, _ = om.axes((0, 0, -1), (1.0, 0.0, 0.3))
        self.assertEqual(r((x,))[0], X)

    def test_turns(self):
        # Turn left once: the part turns +90 about Z, so the stock's X is the part's -Y.
        self.assertEqual(r(om.axes((0, 0, -1), X, turns=1))[0], (0.0, -1.0, 0.0))
        self.assertEqual(r(om.axes((0, 0, -1), X, turns=2))[0], (-1.0, 0.0, 0.0))
        self.assertEqual(r(om.axes((0, 0, -1), X, turns=-1))[0], (0.0, 1.0, 0.0))
        self.assertEqual(r(om.axes((0, 0, -1), X, turns=4)), (X, Y, Z))

    def test_flip_turns_over_about_x(self):
        self.assertEqual(r(om.axes((0, 0, -1), X, flip=True)), (X, (0.0, -1.0, 0.0), (0.0, 0.0, -1.0)))

    def test_right_handed(self):
        for turns in range(4):
            for flip in (False, True):
                x, y, z = om.axes((0.3, -1, 0.2), (0.0, 0.0, 1.0), turns=turns, flip=flip)
                cz = om.rm.cross(x, y)
                self.assertAlmostEqual(om.rm.dot(cz, z), 1.0)

    def test_edge_along_up_is_refused(self):
        with self.assertRaises(om.rm.RigError):
            om.axes((0, 0, -1), Z)

    def test_two_round_sections_lying_flat(self):
        # Drawn with one section along Z and the other along Y: they end up along X and Y.
        self.assertEqual(r(om.axes_from(Z, om.ALONG_X, Y, om.ALONG_Y)), (Z, Y, (-1.0, 0.0, 0.0)))

    def test_axis_roles(self):
        for a in range(3):
            for b in range(3):
                if a == b:
                    with self.assertRaises(om.rm.RigError):
                        om.axes_from(X, a, Y, b)
                    continue
                f = r(om.axes_from(Y, a, Z, b))
                self.assertEqual((f[a], f[b]), (Y, Z))
                for turns in range(4):
                    for flip in (False, True):
                        f = om.axes_from((1, 2, 0.5), a, (0.1, -1, 3), b, turns, flip)
                        self.assertAlmostEqual(om.rm.dot(om.rm.cross(f[0], f[1]), f[2]), 1.0)
                        self.assertIsNotNone(om.carrier((1, 2, 0.5), f))   # the first stays exact

    def test_axes_not_quite_square(self):
        lean = (math.sin(math.radians(2)), math.cos(math.radians(2)), 0.0)
        self.assertEqual(r(om.axes_from(X, om.ALONG_X, lean, om.ALONG_Y)), (X, Y, Z))
        self.assertAlmostEqual(om.off_square(X, lean), 2.0)
        self.assertAlmostEqual(om.off_square(X, Y), 0.0)

    def test_parallel_axes_are_refused(self):
        with self.assertRaises(om.rm.RigError):
            om.axes_from(X, om.ALONG_X, (-2.0, 0.0, 0.0), om.ALONG_Y)

    def test_carrier(self):
        self.assertEqual([om.carrier(v, (X, Y, Z)) for v in (X, (0, -3, 0), Z, (1, 1, 0))], [0, 1, 2, None])
        self.assertEqual(om.carrier(X, om.axes_from(X, om.ALONG_X, Y, om.ALONG_Y, turns=1)), om.ALONG_Y)

    def test_most_square(self):
        self.assertEqual(om.most_square((1, 0.1, 0), (X, Y, Z)), Z)
        self.assertEqual(om.most_square(X, (X, Y, Z)), Y)

    def test_round_face_takes_x_from_the_parts_own_axes(self):
        # A turned part drawn along each of its own axes, standing on its end face.
        for normal in (X, Y, Z, (0.0, 0.0, -1.0)):
            own = om.most_square(normal, (X, Y, Z))
            x, y, z = om.axes(normal, own, om.SITS_DOWN)
            self.assertEqual(r((x,))[0], own)
            self.assertAlmostEqual(om.rm.dot(z, normal), -1.0)
            self.assertAlmostEqual(om.rm.dot(om.rm.cross(x, y), z), 1.0)

    def test_bottom_center(self):
        pts = [(x, y, z) for x in (0, 4) for y in (0, 2) for z in (1, 3)]
        self.assertEqual(r((om.bottom_center(pts, (X, Y, Z)),))[0], (2.0, 1.0, 1.0))
        # Standing on the -Y side: "bottom" is the lowest Y.
        frame = om.axes((0, -1, 0), X)
        self.assertEqual(r((om.bottom_center(pts, frame),))[0], (2.0, 0.0, 2.0))


if __name__ == '__main__':
    unittest.main()
