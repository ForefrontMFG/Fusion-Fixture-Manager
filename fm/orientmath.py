"""Orient Part: which way the part should sit in the stock, from a picked face and edge, or from
one or two picked axes (round sections). No Fusion dependency; directions are (x, y, z) tuples in
the design's world coordinates.

The result is the part's own directions that become the stock's X, Y and Z (FM_Part's axes):
  Z (up)  the picked face's outward normal when it faces up at the spindle, or the opposite
          when it sits down on the jaws
  X       along the picked edge, made square to Z
  turns   quarter turns about Z, counter-clockwise seen from above (Turn left = +1)
  flip    turn over about X: the old bottom faces up, X stays
With axes (axes_from), each picked axis is told which stock axis it runs along instead.
"""

import math

from . import rigmath as rm

SITS_DOWN = 'down'
FACES_UP = 'up'
ALONG_X, ALONG_Y, UP = 0, 1, 2        # the stock axis a picked axis runs along


def axes(normal, edge_dir, mode=SITS_DOWN, turns=0, flip=False):
    """(x, y, z) unit vectors: the part directions that end up along the stock's X, Y, Z."""
    n = rm.unit(normal)
    z = rm.scale(n, -1.0) if mode == SITS_DOWN else n
    x = rm.x_axis(edge_dir, z, 'The X edge')
    return _turned(x, rm.cross(z, x), z, turns, flip)


def axes_from(first, along, second=None, second_along=ALONG_Y, turns=0, flip=False):
    """Like axes(), from picked axes: `first` runs along the stock axis `along` exactly, `second`
    along `second_along` as near as it can while square to the first."""
    if along == second_along:
        raise rm.RigError('The two axes can\'t both run along {}. Change one of them.'.format(
            'XYZ'[along] if along != UP else 'Z (up)'))
    a = rm.unit(first)
    b = rm.flat(second, a)
    if rm.norm(b) < 1e-3 * rm.norm(second):
        raise rm.RigError('The two axes are parallel. Pick a second axis that crosses the first.')
    out = [None, None, None]
    out[along], out[second_along] = a, rm.unit(b)
    k = 3 - along - second_along
    out[k] = rm.cross(out[(k + 1) % 3], out[(k + 2) % 3])
    return _turned(out[0], out[1], out[2], turns, flip)


def off_square(first, second):
    """Degrees the two axes are away from 90 deg to each other."""
    return math.degrees(math.asin(min(1.0, abs(rm.dot(rm.unit(first), rm.unit(second))))))


def most_square(direction, candidates):
    """The candidate direction closest to square with `direction` (the first of equals)."""
    d = rm.unit(direction)
    return min(candidates, key=lambda c: round(abs(rm.dot(d, rm.unit(c))), 6))


def carrier(direction, frame):
    """Which stock axis (0, 1, 2) a part direction lies along in the frame, or None."""
    d = rm.unit(direction)
    for i, a in enumerate(frame):
        if abs(abs(rm.dot(d, a)) - 1.0) < 1e-6:
            return i
    return None


def _turned(x, y, z, turns, flip):
    if flip:
        y, z = rm.scale(y, -1.0), rm.scale(z, -1.0)
    k = turns % 4
    # The part turns +90 deg * k, so the stock's X takes the part direction at -90 deg * k.
    c, s = (1, 0, -1, 0)[k], (0, -1, 0, 1)[k]   # cos, sin of -90 deg * k
    x2 = rm.add(rm.scale(x, c), rm.scale(y, s))
    y2 = rm.cross(z, x2)
    return x2, y2, z


def extents(points, frame):
    """(lo, hi) of points measured along the frame's (x, y, z) unit vectors."""
    pts = [tuple(rm.dot(p, a) for a in frame) for p in points]
    lo = tuple(min(p[i] for p in pts) for i in range(3))
    hi = tuple(max(p[i] for p in pts) for i in range(3))
    return lo, hi


def bottom_center(points, frame):
    """The bottom center of the points' box in the frame, back in world coordinates."""
    lo, hi = extents(points, frame)
    local = ((lo[0] + hi[0]) / 2.0, (lo[1] + hi[1]) / 2.0, lo[2])
    out = (0.0, 0.0, 0.0)
    for k, a in zip(local, frame):
        out = rm.add(out, rm.scale(a, k))
    return out


def describe(size):
    """'Part in the stock: X 76.2 x Y 50.8 x Z 25.4 mm' from the part's box size (cm)."""
    return 'Part in the stock: X {:g} x Y {:g} x Z {:g} mm'.format(*(round(v * 10.0, 3) for v in size))
