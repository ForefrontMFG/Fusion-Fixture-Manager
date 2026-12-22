"""Dovetail stock: OP1 cuts a dovetail on top of the stock, OP2 holds the stock by it on a dovetail
fixture. No Fusion dependency; lengths in cm unless a name says mm.

Heights from the stock bottom in OP1 (the part is the right way up for OP2, i.e. upside down):

    0 .. PartLift              OP2 top facing (the rule's "top", 0.5 mm)
    PartLift .. +part height   the part
    .. + DovetailGap + extra   part to the mounting surface (the land): at least DovetailGap, plus
                               whatever rounding StockZ up adds
    M = mounting surface       the land; FM_OP2 sits here (OP2Inset = StockZ - M)
    M .. M + DovetailHeight    the dovetail
    .. StockZ                  OP1 facing above the dovetail (DovetailFacing, exactly)

The profile (across Y, the dovetail runs along X) follows the shop's Parametric Stock Prep: a
land DovetailLand wide at M (the face steps down DovetailRelief outside it), the throat
DovetailWidth wide at M, flanks at DovetailAngle rising to DovetailTop wide, then straight up to
the top. Each throat corner is drawn the way CAM likes it (as in Parametric Stock Prep): the flank
runs into an arc of the cutter's corner radius (DovetailToolRadius), centred where a real fillet's
would be, and the arc turns straight down into a short vertical wall that meets the land square.
The land and the flanks stay clean faces to pick (see throat()). A pin slot
DovetailPinDia wide runs in from the -Y flank at X = DovetailPinOffset + DovetailShift, ending in a
half round centred DovetailSlotEnd past the centre line. The entry flares out at DovetailFlareAngle
over the last DovetailFlareDepth before the dovetail's outer edge, and the slot's vertical corners
(wall to flare, flare to dovetail) are rounded DovetailSlotRadius. DovetailShift moves the slot and the OP2
mount point together, so the part shifts along the fixture and the pin still fits.

On a round bar the profile is the same and every cut runs out to the edge of the bar. A land wider
than the bar simply covers all of it.
"""

import math

from . import stockmath as sm

# name: (default expression, unit, what it is). Order is the order they're created in.
PARAMS = [
    ('DovetailWidth', '8 mm', 'mm', 'Dovetail width at the throat (the mounting surface)'),
    ('DovetailHeight', '2.5 mm', 'mm', 'Dovetail height above the mounting surface'),
    ('DovetailAngle', '60 deg', 'deg', 'Dovetail flank angle'),
    ('DovetailTop', 'DovetailWidth + DovetailHeight', 'mm', 'Width where the flanks end'),
    ('DovetailLand', '24 mm', 'mm', 'Mounting surface (land) width, from the dovetail fixture'),
    ('DovetailRelief', '0.25 mm', 'mm', 'Step down outside the land'),
    ('DovetailToolRadius', '0.25 mm', 'mm', 'Dovetail cutter corner radius: the arc above the short wall in each throat corner'),
    ('DovetailFacing', '0.5 mm', 'mm', 'OP1 facing above the dovetail'),
    ('DovetailGap', '3 mm', 'mm', 'Mounting surface to the part, at least (rounding the stock length adds to it)'),
    ('DovetailPinDia', '4.025 mm', 'mm', 'Pin slot width (4 mm pin)'),
    ('DovetailPinOffset', '5 mm', 'mm', 'Pin slot from the stock centre along X, from the dovetail fixture'),
    ('DovetailSlotEnd', '0.75 mm', 'mm', 'Pin slot end: its half round is centred this far past the centre line'),
    ('DovetailShift', '0 mm', 'mm', 'Moves the part along the fixture: the pin slot and OP2 mount move together'),
    ('DovetailFlareDepth', '1.5 mm', 'mm', 'Pin slot entry flare: how far in from the dovetail\'s outer edge it starts'),
    ('DovetailFlareAngle', '60 deg', 'deg', 'Pin slot entry flare angle, from the dovetail\'s outer edge'),
    ('DovetailSlotRadius', '1 mm', 'mm', 'Pin slot corner radius (wall to flare, flare to dovetail)'),
]
NAMES = [p[0] for p in PARAMS]

# Values a dovetail fixture carries in the library (mm), and the job parameter each one sets.
FIXTURE_KEYS = [('width_mm', 'DovetailWidth', 'Throat width'), ('height_mm', 'DovetailHeight', 'Height'),
                ('land_mm', 'DovetailLand', 'Land width'), ('pin_offset_mm', 'DovetailPinOffset', 'Pin offset')]
FIXTURE_DEFAULTS = {'width_mm': 8.0, 'height_mm': 2.5, 'land_mm': 24.0, 'pin_offset_mm': 5.0}


def register_defaults(rigged, existing):
    """The dovetail sizes Register starts with: what Rig Fixture measured (`rigged`, with a 'rigged'
    time), unless the library entry `existing` already has sizes and was saved after that."""
    saved = (existing or {}).get('dovetail')
    if rigged and (not saved or rigged.get('rigged', '') > existing.get('updated', '')):
        return {key: rigged[key] for key, _, _ in FIXTURE_KEYS if rigged.get(key) is not None}
    return saved or {}



def is_dovetail_fixture(rigged, existing):
    """Whether Register starts on the Dovetail fixture type: the library entry has sizes, or Rig
    Fixture measured them since it was last registered (so choosing plain Fixture sticks)."""
    existing = existing or {}
    return bool(existing.get('dovetail')) or bool(
        rigged and rigged.get('rigged', '') > existing.get('updated', ''))


SHAPE_DOVETAIL = 'dovetail'
SHAPE_DOVETAIL_ROUND = 'dovetail_round'
DOVETAIL_SHAPES = (SHAPE_DOVETAIL, SHAPE_DOVETAIL_ROUND)


class DovetailSize(sm.StockSize):
    """StockSize plus inset: OP2Inset, the stock above the mounting surface; and gap: what is
    really left between the part and the mounting surface."""

    def __init__(self, base, inset, gap, round_bar=False):
        super().__init__(base.size, base.top, base.lift, base.lift_changed, base.lift_needed, base.side_min)
        self.inset, self.gap, self.round_bar = inset, gap, round_bar


def size(part_lo, part_hi, rule, dims, lift_now=None, round_bar=False, radius=None):
    """Stock for dovetail prep. dims (cm): height, facing, gap, land. X/Y as for a box, but StockY
    is at least the land plus a side allowance each side. Z: the OP2 top facing (rule top) under
    the part, then the part, the gap, the dovetail and the OP1 facing; rounded up, with the extra
    going into the gap, so OP1 faces off only what was asked. round_bar: X and Y are the bar's diameter, sized
    to the part alone (radius as in stockmath.size); the land ends at the bar's edge."""
    rule = sm.rule_from(rule)
    base = sm.size(part_lo, part_hi, rule, sm.SHAPE_ROUND if round_bar else sm.SHAPE_BOX, radius=radius)
    top, step = rule['top_cm'], rule['round_cm']
    h = part_hi[2] - part_lo[2]
    need = top + h + dims['gap'] + dims['height'] + dims['facing']
    sz = sm.round_up(need, step)
    lift = top
    inset = dims['height'] + dims['facing']
    gap = sz - lift - h - inset
    lift_now = part_lo[2] if lift_now is None else lift_now
    sy = base.size[1]
    if not round_bar:
        sy = max(sy, sm.round_up(dims.get('land', 0.0) + 2.0 * rule['side_cm'], step))
    out = sm.StockSize((base.size[0], sy, sz), top, lift, abs(lift - lift_now) > 1e-6, None,
                       base.side_min)
    return DovetailSize(out, inset, gap, round_bar)


def throat(radius, angle):
    """The throat corner, as offsets from the flank's foot (half the throat width out, on the land):
    (out, up, wall). The vertical wall sits `out` further out than the foot and runs from the land
    up to `wall`, where the arc (radius, tangent to the wall) starts; the flank and wall would meet
    `up` above the land. A fillet between that wall and the flank gives the arc. All zero with no
    radius."""
    if radius <= 0:
        return 0.0, 0.0, 0.0
    out = radius / math.tan(angle / 2.0) - radius
    return out, out * math.tan(angle), radius


def check(stock_x, stock_y, v, round_bar=False):
    """Problems with the dovetail on this stock (cm; v: name -> value in cm or radians). For a
    round bar stock_x is the diameter."""
    p = []
    if v['DovetailTop'] <= v['DovetailWidth']:
        p.append('The dovetail must be wider at the top than at the throat.')
    if v['DovetailLand'] < v['DovetailTop'] + 2 * v['DovetailToolRadius']:
        p.append('The land must be wider than the top of the dovetail.')
    if round_bar:
        if v['DovetailTop'] + 2 * v['DovetailToolRadius'] >= stock_x:
            p.append('The bar is too small: its diameter must be wider than the top of the dovetail.')
    elif v['DovetailLand'] >= stock_y:
        p.append('The land must be narrower than the stock (StockY).')
    flank = (v['DovetailTop'] - v['DovetailWidth']) / 2.0 * math.tan(v['DovetailAngle'])
    if flank > v['DovetailHeight'] + 1e-9:
        p.append('The flanks reach above the dovetail height: lower DovetailTop or the angle.')
    if not 0 < v['DovetailAngle'] < math.pi / 2:
        p.append('The dovetail angle must be between 0 and 90 deg.')
    elif throat(v['DovetailToolRadius'], v['DovetailAngle'])[1] >= flank:
        p.append('The cutter radius is too big for the flanks: lower DovetailToolRadius.')
    x = v['DovetailPinOffset'] + v['DovetailShift']
    wall = abs(x) + v['DovetailPinDia'] / 2.0
    if (math.hypot(wall, v['DovetailSlotEnd']) if round_bar else wall) > stock_x / 2.0:
        p.append('The pin slot falls off the end of the stock.')
    if v['DovetailFlareDepth'] >= v['DovetailTop'] / 2.0 or v['DovetailFlareAngle'] <= 0:
        p.append('The pin slot flare must start inside the dovetail and have an angle.')
    flare = v['DovetailFlareDepth'] / math.tan(v['DovetailFlareAngle']) if v['DovetailFlareAngle'] > 0 else 0
    if x - v['DovetailPinDia'] / 2.0 - flare <= 0 or v['DovetailSlotEnd'] <= 0:
        p.append('Keep the pin slot on the +X side and its end past the centre line.')
    return p


def describe(result, fmt):
    sx, sy, sz = result.size
    stock = ('Round bar: {} diameter x {}'.format(fmt(sx), fmt(sz)) if result.round_bar else
             'Stock: {} x {} x {}'.format(fmt(sx), fmt(sy), fmt(sz)))
    return ['Dovetail stock (the part sits upside down in OP1: its OP2 top faces the stock bottom).', stock,
            'OP2 top facing (PartLift): {}. Part to mounting surface: {}.'.format(fmt(result.lift), fmt(result.gap)),
            'Above the mounting surface (OP2Inset): {}'.format(fmt(result.inset))]
