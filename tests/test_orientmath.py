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

    def test_bottom_center(self):
        pts = [(x, y, z) for x in (0, 4) for y in (0, 2) for z in (1, 3)]
        self.assertEqual(r((om.bottom_center(pts, (X, Y, Z)),))[0], (2.0, 1.0, 1.0))
        # Standing on the -Y side: "bottom" is the lowest Y.
        frame = om.axes((0, -1, 0), X)
        self.assertEqual(r((om.bottom_center(pts, frame),))[0], (2.0, 0.0, 2.0))


if __name__ == '__main__':
    unittest.main()
