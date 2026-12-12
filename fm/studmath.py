"""Add Stud Pattern: where the four zero-point stud holes go, and how they're cut. No Fusion
dependency; points and directions are (x, y, z) tuples in cm, like the Fusion API.

Lang Quick-Point style: four studs on the corners of a 52 or 96 mm square. Each hole is a
counterbore (the stud's locating bore) over a tapped hole, with a chamfer where the counterbore
meets the mounting face. Depths are measured from the mounting face.
"""

import math

from . import rigmath as rm

PATTERNS = ('52', '96')

# Defaults per pattern, in mm and degrees: the shop's Lang spec.
DEFAULT_SPEC = {
    '52': {'cbore_dia': 12.025, 'cbore_depth': 6.0, 'thread': 'M8x1.25', 'tap_dia': 6.8,
           'thread_depth': 18.0, 'hole_depth': 20.0, 'tip_angle': 140.0, 'chamfer': 0.7,
           'thread_chamfer_dia': 8.5},
    '96': {'cbore_dia': 16.025, 'cbore_depth': 6.0, 'thread': 'M10x1.5', 'tap_dia': 8.5,
           'thread_depth': 22.0, 'hole_depth': 24.0, 'tip_angle': 140.0, 'chamfer': 0.7,
           'thread_chamfer_dia': 10.5},
}
FIELDS = ('cbore_dia', 'cbore_depth', 'thread', 'tap_dia', 'thread_depth', 'hole_depth', 'tip_angle', 'chamfer',
          'thread_chamfer_dia')


class StudError(ValueError):
    pass


def spec_from(saved, pattern):
    """The spec for a pattern: saved values over the defaults; bad or missing values fall back."""
    out = dict(DEFAULT_SPEC[pattern])
    for k, v in ((saved or {}).get(pattern) or {}).items():
        if k not in out:
            continue
        if k == 'thread':
            if isinstance(v, str) and v.strip():
                out[k] = v.strip()
        elif isinstance(v, (int, float)) and v >= 0:
            out[k] = float(v)
    return out


def check(spec):
    """Problems with a spec, as text lines (empty when it can be cut)."""
    p = []
    if spec['tap_dia'] <= 0 or spec['cbore_dia'] <= spec['tap_dia']:
        p.append('The counterbore must be wider than the tap drill.')
    if spec['cbore_depth'] <= 0:
        p.append('The counterbore needs some depth.')
    if spec['hole_depth'] <= spec['cbore_depth']:
        p.append('The hole must go deeper than the counterbore.')
    if not spec['cbore_depth'] < spec['thread_depth'] <= spec['hole_depth']:
        p.append('The thread must end below the counterbore and no deeper than the hole.')
    if not 0 < spec['tip_angle'] < 180:
        p.append('The drill point angle must be between 0 and 180 degrees.')
    if spec['chamfer'] < 0 or spec['chamfer'] * 2 >= spec['cbore_dia']:
        p.append('The chamfer is too big for the counterbore.')
    t = spec['thread_chamfer_dia']
    if t and not spec['tap_dia'] < t < spec['cbore_dia']:
        p.append('The thread chamfer diameter must be between the tap drill and the counterbore (0 for none).')
    return p


def corners(center, normal, x_dir, pattern):
    """The four stud hole centers (cm) on the face plane: the corners of the pattern's square,
    with its sides along x_dir and normal x x_dir."""
    if pattern not in PATTERNS:
        raise StudError('Unknown pattern {}.'.format(pattern))
    n = rm.unit(normal)
    try:
        x = rm.x_axis(x_dir, n, 'The X edge')
    except rm.RigError as ex:
        raise StudError(str(ex))
    y = rm.cross(n, x)
    h = int(pattern) / 20.0   # half the side, in cm
    return [rm.add(center, rm.add(rm.scale(x, sx * h), rm.scale(y, sy * h)))
            for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]


def turn(x_dir, normal, degrees):
    """x_dir turned about the face normal by `degrees`, counter-clockwise looking at the face from
    outside (so a pattern on a fixture's underside turns clockwise seen from above)."""
    n = rm.unit(normal)
    x = rm.x_axis(x_dir, n, 'The X edge')
    a = math.radians(degrees)
    return rm.add(rm.scale(x, math.cos(a)), rm.scale(rm.cross(n, x), math.sin(a)))


def origin_frame(center, normal, x_dir):
    """FM_ZP_<pattern> frame (origin, x, z): on the face, Z into the part (the fixture's up when the
    face is its underside), X along the pattern's side."""
    z = rm.scale(rm.unit(normal), -1.0)
    return center, rm.x_axis(x_dir, z, 'The X edge'), z


def describe(spec, pattern):
    return ('{} mm pattern: 4 x {} thread {:g} deep (hole {:g}, {:g} deg point), '
            'counterbore {:g} x {:g} deep, {:g} x 45 deg chamfer{}'.format(
                pattern, spec['thread'], spec['thread_depth'], spec['hole_depth'], spec['tip_angle'],
                spec['cbore_dia'], spec['cbore_depth'], spec['chamfer'],
                ', thread chamfer to {:g} dia'.format(spec['thread_chamfer_dia']) if spec['thread_chamfer_dia'] else ''))
