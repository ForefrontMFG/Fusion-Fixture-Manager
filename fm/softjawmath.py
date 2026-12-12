"""Soft jaw pocket rules. No Fusion dependency.

Frame (the "pocket frame", cm): Z up out of the jaw tops, Y across the jaws (the vise's closing
axis), X along the jaws. The pocket floor is where the part's resting face sits, `grip` below the
jaw tops. The pocket's outline is the part's outline through the grip (the union of sections at
several heights), grown by a clearance along X and across Y. Every sharp outside corner of the
part gets a relief circle the size of the end mill, so the mill can clear the corner. Part features
below the floor (bosses on the resting side) get their own deeper relief pockets.

Corner reliefs are drilled: the relief circle passes through the corner tip pushed out `overlap`
along the bisector, and crosses each wall `overlap` past the point where the end mill, profiling
the pocket, becomes tangent to that wall. The drill clears the corner, and the end mill never
runs into it with full engagement.
"""

import math

EPS = 0.001          # cm: sample just inside each height band, never on a face
SHARP_DEG = 5.0      # corners turning less than this are smooth
LEVEL_TOL = 1e-4     # cm: heights closer than this are the same level

DEFAULTS = {
    'grip_cm': 0.5,            # first-time default; the dialog starts from the measured grip
    'clear_closing_cm': 0.0,   # line to line in the closing axis
    'clear_along_cm': 0.1,     # 1 mm along the jaws
    'tool_cm': 0.635,          # 1/4" end mill that profiles the pocket
    'overlap_cm': 0.025,       # relief reaches this far past the corner tip and the mill's tangent points
    'boss': True,              # relieve part features below the floor
    'boss_clear_cm': 0.05,
    'boss_extra_cm': 0.05,
}


def rule_from(saved):
    out = dict(DEFAULTS)
    for k, v in (saved or {}).items():
        if k not in out or v is None:
            continue
        if isinstance(DEFAULTS[k], bool):
            if isinstance(v, bool):
                out[k] = v
            elif isinstance(v, str) and v.strip().lower() in ('true', 'false', '1', '0', 'yes', 'no'):
                out[k] = v.strip().lower() in ('true', '1', 'yes')
            elif isinstance(v, (int, float)):
                out[k] = bool(v)
        else:
            try:
                f = float(v)
            except (TypeError, ValueError):
                continue
            if f >= 0:
                out[k] = f
    return out


def levels(face_levels, lo, hi):
    """Sorted distinct heights in [lo, hi]: the band's ends and every flat face level inside it."""
    pts = sorted([lo, hi] + [z for z in face_levels if lo < z < hi])
    out = []
    for z in pts:
        if not out or z - out[-1] > LEVEL_TOL:
            out.append(z)
    return out


def samples(band_levels):
    """Section heights for a band split at band_levels: just inside each end of every interval,
    and its middle. Prismatic parts change shape only at flat faces, so this catches every
    section; tapers are widest at an end, which is sampled."""
    out = []
    for a, b in zip(band_levels, band_levels[1:]):
        if b - a <= 2 * EPS:
            out.append((a + b) / 2.0)
            continue
        out += [a + EPS, (a + b) / 2.0, b - EPS]
    return out


def boss_bands(face_levels, part_lo, floor):
    """Below the floor: [(bottom, [section heights])] per interval between flat face levels, from
    the lowest up to the floor. Each band's relief goes from its bottom up to the floor; deeper
    features show in deeper bands too, so each gets the depth it needs and no more."""
    if part_lo >= floor - LEVEL_TOL:
        return []
    lv = levels(face_levels, part_lo, floor)
    return [(a, samples([a, b])) for a, b in zip(lv, lv[1:])]


def shifts(along, closing):
    """Copies of the outline to draw for a clearance (cm) along X and across Y. For an outline
    with square sides this grows each side by exactly its clearance."""
    xs = [0.0] + ([-along, along] if along > 1e-9 else [])
    ys = [0.0] + ([-closing, closing] if closing > 1e-9 else [])
    return [(x, y) for x in xs for y in ys]


def _unit(v):
    n = math.hypot(v[0], v[1])
    return (v[0] / n, v[1] / n) if n > 1e-12 else (0.0, 0.0)


def corner_turn_deg(n1, n2):
    """Angle between the two faces' outward normals (2D) at a corner: 0 = smooth."""
    a, b = _unit(n1), _unit(n2)
    dot = max(-1.0, min(1.0, a[0] * b[0] + a[1] * b[1]))
    return math.degrees(math.acos(dot))


def bisector(n1, n2):
    """Outward direction at a corner: between the two faces' outward normals."""
    a, b = _unit(n1), _unit(n2)
    return _unit((a[0] + b[0], a[1] + b[1]))


def relief(tip, n1, n2, tool_cm, along=0.0, closing=0.0, overlap_cm=0.025):
    """Drilled relief circle (center, radius) for a sharp outside corner of the part at tip (2D,
    cm) between faces with outward normals n1, n2. With clearance the corner moves out with the
    outline. None when the corner is smooth or there is no end mill."""
    turn = corner_turn_deg(n1, n2)
    if tool_cm <= 1e-9 or turn < SHARP_DEG:
        return None
    b = bisector(n1, n2)            # outward
    if b == (0.0, 0.0):
        return None
    sx = math.copysign(along, b[0]) if abs(b[0]) > 1e-6 else 0.0
    sy = math.copysign(closing, b[1]) if abs(b[1]) > 1e-6 else 0.0
    half = (math.pi - math.radians(turn)) / 2.0     # half the corner's angle inside the part
    r_mill, e = tool_cm / 2.0, max(0.0, overlap_cm)
    reach = r_mill / math.tan(half) + e             # along each wall from the tip
    s = (reach * reach - e * e) / (2.0 * (e + reach * math.cos(half)))   # center, in from the tip
    return ((tip[0] + sx - b[0] * s, tip[1] + sy - b[1] * s), s + e)


def relief_diameter_square(tool_cm, overlap_cm):
    """The relief (drill) diameter at a 90 deg corner, for the result text."""
    res = relief((0.0, 0.0), (-1.0, 0.0), (0.0, -1.0), tool_cm, overlap_cm=overlap_cm)
    return 2.0 * res[1] if res else 0.0


def dedupe(circles, tol=1e-4):
    out = []
    for c, r in circles:
        if not any(abs(c[0] - d[0]) < tol and abs(c[1] - d[1]) < tol and abs(r - s) < tol for d, s in out):
            out.append((c, r))
    return out


def check(rule, jaw_top, part_hi):
    """Problems with the entered values (cm), as messages."""
    out = []
    if rule['grip_cm'] <= 0:
        out.append('Enter a grip depth above 0.')
    if rule['clear_closing_cm'] < 0 or rule['clear_along_cm'] < 0:
        out.append('Clearances can\'t be negative.')
    if rule['tool_cm'] < 0:
        out.append('The end mill can\'t be negative (0 = no corner reliefs).')
    if rule.get('overlap_cm', 0) < 0:
        out.append('The relief overlap can\'t be negative.')
    if part_hi is not None and part_hi - (jaw_top - rule['grip_cm']) < 1e-4:
        out.append('The part would sit entirely inside the jaws: reduce the grip depth.')
    return out


def describe(rule, grip_now_cm, inset_name, inset_old_cm, inset_new_cm, corners, boss_bands_n, fmt):
    """Result text for the dialog. fmt(cm) formats a length."""
    lines = ['Floor {} below the jaw tops, on the part\'s resting face.'.format(fmt(rule['grip_cm']))]
    if abs(inset_new_cm - inset_old_cm) > 1e-5:
        lines.append('{}: {} -> {} (moves the part {} so it sits on the floor; it sits {} deep now).'.format(
            inset_name, fmt(inset_old_cm), fmt(inset_new_cm),
            'deeper' if inset_new_cm > inset_old_cm else 'up', fmt(grip_now_cm)))
    lines.append('Clearance: {} across the jaws, {} along them.'.format(
        fmt(rule['clear_closing_cm']), fmt(rule['clear_along_cm'])))
    if rule['tool_cm'] > 0:
        lines.append('{} corner relief{} for a {} end mill: drill {} at square corners.'.format(
            corners, '' if corners == 1 else 's', fmt(rule['tool_cm']),
            fmt(relief_diameter_square(rule['tool_cm'], rule.get('overlap_cm', 0.0)))))
    else:
        lines.append('No corner reliefs.')
    if rule['boss']:
        lines.append('Below the floor: {}.'.format(
            '{} relief depth{}'.format(boss_bands_n, '' if boss_bands_n == 1 else 's') if boss_bands_n
            else 'nothing to relieve'))
    return '\n'.join(lines)
