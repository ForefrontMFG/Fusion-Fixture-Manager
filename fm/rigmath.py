"""Rig: turn picks on a fixture model into FM_ joint origin frames. No Fusion dependency.

Points and directions are (x, y, z) tuples in the fixture file's root (world) coordinates, in cm.
Every joint origin gets Z = the picked "up" direction and X along the picked edge (made square to
Z), except where the add-in's convention fixes X:
  vise / chuck jaw seats   X toward the vise center / chuck axis
  jaw bolt and grips       X from FM_Bolt toward FM_Grip

plan() returns {joint origin name: (origin, x_axis, z_axis)}.
"""

import itertools
import math

from . import jawmath as jm

MOUNT = 'FM_Mount'
PATTERNS_MM = (52, 96)
_TOL_MM = 0.3


class RigError(Exception):
    pass


# ------------------------------------------------------------------ vectors

def add(a, b):
    return tuple(x + y for x, y in zip(a, b))


def sub(a, b):
    return tuple(x - y for x, y in zip(a, b))


def scale(a, k):
    return tuple(x * k for x in a)


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def cross(a, b):
    return (a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0])


def norm(a):
    return math.sqrt(dot(a, a))


def unit(a):
    n = norm(a)
    if n < 1e-9:
        raise RigError('A direction has no length.')
    return scale(a, 1.0 / n)


def mean(points):
    points = list(points)
    if not points:
        raise RigError('Nothing picked.')
    return tuple(sum(c) / len(points) for c in zip(*points))


def flat(v, up):
    """`v` with its component along `up` removed (up must be a unit vector)."""
    return sub(v, scale(up, dot(v, up)))


def x_axis(direction, up, what='X along'):
    """A unit X square to `up`, from a direction that may lean out of the plane."""
    d = flat(direction, up)
    if norm(d) < 1e-6:
        raise RigError('{} runs along Up. Pick an edge that lies flat as the part sits.'.format(what))
    return unit(d)


# ------------------------------------------------------------------ patterns

def squares(points, up, patterns_mm=PATTERNS_MM, tol_mm=_TOL_MM):
    """Find stud / receiver patterns among hole centers: every 4 points that make a square of a
    pattern's size (seen from above). Returns [(pattern, center), ...]; each point is used once,
    larger patterns first so a 52 inside a 96 isn't stolen."""
    pts = [tuple(p) for p in points]
    found, used = [], set()
    for pattern in sorted(patterns_mm, reverse=True):
        side = pattern / 10.0
        tol = tol_mm / 10.0
        for combo in itertools.combinations(range(len(pts)), 4):
            if used & set(combo):
                continue
            q = [flat(pts[i], up) for i in combo]
            d = sorted(norm(sub(a, b)) for a, b in itertools.combinations(q, 2))
            if (all(abs(x - side) < tol for x in d[:4])
                    and all(abs(x - side * math.sqrt(2)) < tol * 1.5 for x in d[4:])):
                found.append((str(pattern), mean(pts[i] for i in combo)))
                used |= set(combo)
    return found


def hole_mouth(on_axis, rims, out, tol_cm=0.005):
    """Where a hole opens onto the face that seats: of the circle centers `rims` (edges of flat
    faces looking along `out`), the one on the hole's axis that is farthest out. The axis runs
    through `on_axis` along `out` (a unit vector). None when no rim is on the axis."""
    on = [r for r in rims if norm(flat(sub(r, on_axis), out)) < tol_cm]
    return max(on, key=lambda r: dot(r, out)) if on else None


def dovetail(up, top, flanks, pin=None, center=None, slot_end_cm=0.075):
    """Measure a dovetail fixture. `up`: the top face's outward normal; `top`: points round the edge
    of the surface the stock sits on; `flanks`: (point, outward normal) of the two angled faces that
    hold the dovetail; `pin`: a point on the alignment pin's axis; `center`: the stud pattern's center
    (else the middle of the top, along the dovetail). Returns a dict:
      mount, x       FM_Mount's point (on the top, midway between the flanks) and X direction
      width_mm       the stock's throat width: between the flanks where they meet the top
      land_mm        the top's width across the dovetail
      pin_offset_mm  the pin from the center along X, None without a pin
      angle_deg      flank angle
      notes          things to check
    X runs along the dovetail, toward the pin: the stock's pin slot is on its +X side."""
    up = unit(up)
    if len(flanks) != 2:
        raise RigError('Pick the two angled faces that hold the dovetail, one on each side.')
    if not top:
        raise RigError('Pick the top face the stock sits on.')
    height = dot(top[0], up)
    (p1, n1), (p2, n2) = [(p, unit(n)) for p, n in flanks]
    if dot(n1, up) > -0.05 or dot(n2, up) > -0.05:
        raise RigError('The flanks are the angled faces that lean in over the dovetail (they face down).')
    if norm(flat(n1, up)) < 0.05 or norm(flat(n2, up)) < 0.05:
        raise RigError('A picked flank is flat. Pick the angled faces that hold the dovetail.')
    across = unit(flat(n1, up))
    if abs(dot(across, unit(flat(n2, up))) + 1.0) > 1e-3:
        raise RigError('The two flanks must face each other, one on each side of the dovetail.')

    def meets_top(p, n):
        return (dot(n, p) - dot(n, up) * height) / dot(n, across)

    s1, s2 = meets_top(p1, n1), meets_top(p2, n2)
    width = s2 - s1                       # flank 1 faces along `across`, toward flank 2
    if width <= 0:
        raise RigError('The two flanks overlap. Is the clamp modelled closed past the dovetail?')
    along = cross(up, across)
    spread = [dot(p, along) for p in top]
    sides = [dot(p, across) for p in top]
    mid = dot(center, along) if center else (min(spread) + max(spread)) / 2.0
    mount = tuple(a + b + c for a, b, c in zip(scale(along, mid), scale(across, (s1 + s2) / 2.0), scale(up, height)))
    x, offset, notes = along, None, []
    angles = [math.degrees(math.atan2(norm(flat(n, up)), -dot(n, up))) for n in (n1, n2)]
    if abs(angles[0] - angles[1]) > 0.5:
        notes.append('The flanks have different angles ({:.1f} and {:.1f} deg).'.format(*angles))
    if center and abs(dot(center, across) - (s1 + s2) / 2.0) > 0.01:
        notes.append('The dovetail is {:.2f} mm off the center of the stud pattern. If the clamp is modelled '
                     'open or closed, the width is off too.'.format(
                         10.0 * abs(dot(center, across) - (s1 + s2) / 2.0)))
    if pin:
        d = sub(pin, mount)
        if dot(d, x) < 0:
            x = scale(x, -1.0)
        offset = dot(d, x)
        if offset < 0.01:
            raise RigError('The pin is at the middle of the dovetail, so it can\'t tell which way X goes.')
        # The stock's slot comes in from one side and ends just past the middle (seen from above,
        # the far side is -Y here): a pin beyond that end would hit solid stock.
        if dot(d, cross(up, x)) < -slot_end_cm - 1e-4:
            notes.append('The pin is past the end of the stock\'s pin slot (DovetailSlotEnd). Check the pin hole.')
    return {'mount': mount, 'x': x, 'width_mm': width * 10.0, 'land_mm': (max(sides) - min(sides)) * 10.0,
            'pin_offset_mm': None if offset is None else offset * 10.0, 'angle_deg': angles[0], 'notes': notes}


def position_names(centers, ref, x, up, tol_cm=0.5):
    """Names for receiver positions from where each sits relative to the plate center `ref`:
    Center, Left / Right along X, Front / Back across it (Front = toward -Y of the rig frame).
    Repeats get a number: Left, Left2."""
    y = cross(up, x)
    names, seen = [], {}
    for c in centers:
        d = sub(c, ref)
        dx, dy = dot(d, x), dot(d, y)
        parts = []
        if dx < -tol_cm:
            parts.append('Left')
        elif dx > tol_cm:
            parts.append('Right')
        if dy < -tol_cm:
            parts.append('Front')
        elif dy > tol_cm:
            parts.append('Back')
        name = ''.join(parts) or 'Center'
        seen[name] = seen.get(name, 0) + 1
        names.append(name if seen[name] == 1 else '{}{}'.format(name, seen[name]))
    return names


# ------------------------------------------------------------------ plan

def _studs(points, up, x, plan, single_pattern=None):
    """FM_ZP_<pattern> from stud holes (4 per pattern). One averaged point needs the pattern
    given."""
    if not points:
        return
    found = squares(points, up)
    if not found:
        if single_pattern and len(points) >= 1:
            found = [(single_pattern, mean(points))]
        else:
            raise RigError('The stud picks don\'t make a 52 or 96 mm square. Pick the 4 stud holes of '
                           'each pattern, at the face they sit on.')
    for pattern, center in found:
        plan['FM_ZP_' + pattern] = (center, x, up)


def plan(kind, picks):
    """Joint origin frames for a fixture `kind` from its picks:
      up, x                 Up direction and X-along direction (required)
      plate:   mount, wcs, receivers [points]
      vise:    studs [points], center, base_top?, seat1, seat2
      chuck:   studs [points], center, seat1
      hard_jaw / soft_jaw:  bolt, grip; hard jaws also grip_rev?, grip2?, grip_rev2?, grip3?, grip_rev3?
      fixture: mount, studs? [points]
    Locations are points; optional ones may be None. Raises RigError with what's wrong."""
    up = unit(picks['up'])
    x = x_axis(picks['x'], up)
    out = {}

    def need(key, label):
        if not picks.get(key):
            raise RigError('Pick the {}.'.format(label))
        return picks[key]

    if kind == jm.KIND_PLATE:
        out[jm.PLATE_MOUNT] = (need('mount', 'bottom face'), x, up)
        wcs = need('wcs', 'top face')
        out[jm.PLATE_WCS] = (wcs, x, up)
        found = squares(picks.get('receivers') or [], up)
        if not found:
            raise RigError('The receiver picks don\'t make any 52 or 96 mm square. Pick every receiver '
                           'hole at its top edge (4 per position).')
        # The receivers sit in the top face; their height is the top face's.
        tops = [add(c, scale(up, dot(sub(wcs, c), up))) for _, c in found]
        for (pattern, _), top, name in zip(found, tops, position_names(tops, wcs, x, up)):
            out['FM_ZP_{}_{}'.format(name, pattern)] = (top, x, up)
    elif kind in (jm.KIND_VISE, jm.KIND_CHUCK):
        center = need('center', 'vise center' if kind == jm.KIND_VISE else 'chuck center')
        out[jm.CENTER] = (center, x, up)
        seats = [('seat1', 'FM_JawSeat_A1')] + ([('seat2', 'FM_JawSeat_A2')] if kind == jm.KIND_VISE else [])
        for key, name in seats:
            seat = need(key, 'jaw {} mount'.format(name[-1]))
            out[name] = (seat, x_axis(sub(center, seat), up, 'The jaw mount sits on the center line, so its '
                                      'direction to the center'), up)
        if kind == jm.KIND_VISE and picks.get('base_top'):
            out[jm.BASE_TOP] = (picks['base_top'], x, up)
        _studs(picks.get('studs'), up, x, out)
    elif kind in (jm.KIND_HARD_JAW, jm.KIND_SOFT_JAW):
        bolt = need('bolt', 'jaw mounting point')
        grip = need('grip', 'clamping edge')
        jx = x_axis(sub(grip, bolt), up, 'The clamping edge is right above the mounting point, so the jaw\'s '
                                         'facing direction')
        out[jm.BOLT] = (bolt, jx, up)
        out[jm.GRIP] = (grip, jx, up)
        if kind == jm.KIND_HARD_JAW:
            for key, name in (('grip_rev', jm.GRIP_REV), ('grip2', jm.GRIP + '2'), ('grip_rev2', jm.GRIP_REV + '2'),
                              ('grip3', jm.GRIP + '3'), ('grip_rev3', jm.GRIP_REV + '3')):
                if picks.get(key):
                    out[name] = (picks[key], jx, up)
    else:
        out[MOUNT] = (need('mount', 'stock mount point'), x, up)
        _studs(picks.get('studs'), up, x, out)
    return out


def solve3(cols, b):
    """x with sum(x[i] * cols[i]) == b, for three 3-vectors (Cramer's rule)."""
    def det(a, b_, c):
        return rm_dot(a, cross(b_, c))
    rm_dot = dot
    d = det(*cols)
    if abs(d) < 1e-12:
        raise RigError('The joint offsets do not move the part independently.')
    return (det(b, cols[1], cols[2]) / d, det(cols[0], b, cols[2]) / d, det(cols[0], cols[1], b) / d)
