"""Dovetail stock: OP1 cuts a dovetail on top of the stock, OP2 holds the stock by it on a dovetail
fixture. No Fusion dependency; lengths in cm unless a name says mm.

Heights from the stock bottom in OP1 (the part is the right way up for OP2, i.e. upside down):

    0 .. PartLift              OP2 top facing (the rule's "top", 0.5 mm)
    PartLift .. +part height   the part
    .. + DovetailGap           part to the mounting surface (the land), set per job
    M = mounting surface       the land; FM_OP2 sits here (OP2Inset = StockZ - M)
    M .. M + DovetailHeight    the dovetail
    .. StockZ                  OP1 facing above the dovetail (DovetailFacing + the rounding extra)

The profile (across Y, the dovetail runs along X) follows the shop's Parametric Stock Prep: a
land DovetailLand wide at M (the face steps down DovetailRelief outside it), the throat
DovetailWidth wide at M, flanks at DovetailAngle rising to DovetailTop wide, then straight up to
the top; the cutter's corner radius (DovetailToolRadius) is left in the throat corners. A pin slot
DovetailPinDia wide runs in from the -Y flank at X = DovetailPinOffset + DovetailShift, ending in a
half round centred DovetailSlotEnd past the centre line. The entry flares out at DovetailFlareAngle
over the last DovetailFlareDepth before the dovetail's outer edge, and the slot's vertical corners
(wall to flare, flare to dovetail) are rounded DovetailSlotRadius. DovetailShift moves the slot and the OP2
mount point together, so the part shifts along the fixture and the pin still fits.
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
    ('DovetailToolRadius', '0.25 mm', 'mm', 'Dovetail cutter corner radius left in the throat'),
    ('DovetailFacing', '0.5 mm', 'mm', 'OP1 facing above the dovetail (before rounding)'),
    ('DovetailGap', '3 mm', 'mm', 'Mounting surface to the part'),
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


SHAPE_DOVETAIL = 'dovetail'


class DovetailSize(sm.StockSize):
    """StockSize plus inset: OP2Inset, the stock above the mounting surface."""

    def __init__(self, base, inset, gap):
        super().__init__(base.size, base.top, base.lift, base.lift_changed, base.lift_needed, base.side_min)
        self.inset, self.gap = inset, gap


def size(part_lo, part_hi, rule, dims, lift_now=None):
    """Stock for dovetail prep. dims (cm): height, facing, gap, land. X/Y as for a box, but StockY
    is at least the land plus a side allowance each side. Z: the OP2 top facing (rule top) under
    the part, then the part, the gap, the dovetail and the OP1 facing; rounded up, with the extra
    going on the OP1 facing (above the dovetail)."""
    rule = sm.rule_from(rule)
    base = sm.size(part_lo, part_hi, rule, sm.SHAPE_BOX)
    top, step = rule['top_cm'], rule['round_cm']
    h = part_hi[2] - part_lo[2]
    need = top + h + dims['gap'] + dims['height'] + dims['facing']
    sz = sm.round_up(need, step)
    lift = top
    inset = sz - (lift + h + dims['gap'])
    lift_now = part_lo[2] if lift_now is None else lift_now
    sy = max(base.size[1], sm.round_up(dims.get('land', 0.0) + 2.0 * rule['side_cm'], step))
    out = sm.StockSize((base.size[0], sy, sz), top, lift, abs(lift - lift_now) > 1e-6, None,
                       base.side_min)
    return DovetailSize(out, inset, dims['gap'])


def check(stock_x, stock_y, v):
    """Problems with the dovetail on this stock (cm; v: name -> value in cm or radians)."""
    p = []
    if v['DovetailTop'] <= v['DovetailWidth']:
        p.append('The dovetail must be wider at the top than at the throat.')
    if v['DovetailLand'] < v['DovetailTop'] + 2 * v['DovetailToolRadius']:
        p.append('The land must be wider than the top of the dovetail.')
    if v['DovetailLand'] >= stock_y:
        p.append('The land must be narrower than the stock (StockY).')
    flank = (v['DovetailTop'] - v['DovetailWidth']) / 2.0 * math.tan(v['DovetailAngle'])
    if flank > v['DovetailHeight'] + 1e-9:
        p.append('The flanks reach above the dovetail height: lower DovetailTop or the angle.')
    x = v['DovetailPinOffset'] + v['DovetailShift']
    if abs(x) + v['DovetailPinDia'] / 2.0 > stock_x / 2.0:
        p.append('The pin slot falls off the end of the stock.')
    if v['DovetailFlareDepth'] >= v['DovetailTop'] / 2.0 or v['DovetailFlareAngle'] <= 0:
        p.append('The pin slot flare must start inside the dovetail and have an angle.')
    flare = v['DovetailFlareDepth'] / math.tan(v['DovetailFlareAngle']) if v['DovetailFlareAngle'] > 0 else 0
    if x - v['DovetailPinDia'] / 2.0 - flare <= 0 or v['DovetailSlotEnd'] <= 0:
        p.append('Keep the pin slot on the +X side and its end past the centre line.')
    return p


def describe(result, fmt):
    sx, sy, sz = result.size
    return ['Dovetail stock (the part sits upside down in OP1: its OP2 top faces the stock bottom).','Stock: {} x {} x {}'.format(fmt(sx), fmt(sy), fmt(sz)),
            'OP2 top facing (PartLift): {}. Part to mounting surface: {}.'.format(fmt(result.lift), fmt(result.gap)),
            'Above the mounting surface (OP2Inset): {}'.format(fmt(result.inset))]
