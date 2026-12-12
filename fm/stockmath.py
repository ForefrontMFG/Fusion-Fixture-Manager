"""Stock sizing: StockX/Y/Z and PartLift from the part and a rule. No Fusion dependency; cm.

The part is measured in the stock's own frame (FM_Stock = bottom center of the stock, Z up). X/Y
are taken as the part sits, so an off-center part still gets the side allowance all round:

    StockX = round_up(2 * max(|x_min|, |x_max|) + 2 * side)
    StockY = round_up(2 * max(|y_min|, |y_max|) + 2 * side)
    StockZ = round_up(part height + top + bottom)
    PartLift = StockZ - part height - top
    round bar: StockX = StockY = round_up(2 * (farthest point of the part from the axis) + 2 * side)
               (the part's real outline when `radius` is measured, else its box corner)

Rounding extra in X/Y is split evenly (the stock grows about FM_Stock). In Z it goes under the
part (PartLift grows), so the facing on top stays what was asked. With keep_lift the current
PartLift is kept, the bottom allowance is ignored and the Z extra goes on top instead.

Workholding that needs stock below the part (dovetail prep, a grip strip) passes `under`: the
height the stock must reach below the part. size() reports whether PartLift leaves that much.
"""

import math

SHAPE_BOX = 'box'
SHAPE_ROUND = 'round'
DEFAULT_RULE = {'side_cm': 0.1, 'top_cm': 0.05, 'bottom_cm': 0.635, 'round_cm': 0.3175}


class StockError(ValueError):
    pass


def round_up(value, step):
    if not step or step <= 0:
        return value
    return math.ceil(value / step - 1e-9) * step


def rule_from(d):
    """A complete rule from a saved dict; missing or negative values fall back to the defaults."""
    d = d or {}
    out = {}
    for k, v in DEFAULT_RULE.items():
        try:
            out[k] = float(d.get(k, v))
        except (TypeError, ValueError):
            out[k] = v
        if out[k] < 0:
            out[k] = v
    return out


class StockSize(object):
    """size: (StockX, StockY, StockZ). top: material on top. lift: PartLift (the part's height
    above the stock bottom). lift_changed: lift differs from the job's PartLift now.
    lift_needed: the smallest PartLift the workholding allows (None when nothing is asked)."""

    def __init__(self, size, top, lift, lift_changed, lift_needed, side_min):
        self.size, self.top, self.lift = size, top, lift
        self.lift_changed, self.lift_needed, self.side_min = lift_changed, lift_needed, side_min

    @property
    def lift_ok(self):
        return self.lift_needed is None or self.lift >= self.lift_needed - 1e-6


def size(part_lo, part_hi, rule, shape=SHAPE_BOX, under=None, keep_lift=False, radius=None):
    """Stock for a part whose extents (in the FM_Stock frame) are part_lo..part_hi. keep_lift:
    leave PartLift as it is (the bottom allowance is ignored). radius: the part's farthest point
    from the stock's axis, measured on its real shape (round bar); without it the box corner is
    used, which oversizes round parts by up to 41%."""
    rule = rule_from(rule)
    side, top, bottom, step = rule['side_cm'], rule['top_cm'], rule['bottom_cm'], rule['round_cm']
    if any(hi - lo <= 1e-9 for lo, hi in zip(part_lo, part_hi)):
        raise StockError('The part has no size in one direction. Is it in Model Component?')
    lift_now = part_lo[2]
    if keep_lift and lift_now < -1e-6:
        raise StockError('The part reaches {:.3f} mm below the stock bottom. Raise PartLift first.'.format(
            -lift_now * 10.0))
    half_x = max(abs(part_lo[0]), abs(part_hi[0]))
    half_y = max(abs(part_lo[1]), abs(part_hi[1]))
    if shape == SHAPE_ROUND:
        reach = radius if radius else math.hypot(half_x, half_y)
        d = round_up(2.0 * reach + 2.0 * side, step)
        sx = sy = d
        side_min = d / 2.0 - reach
    else:
        sx = round_up(2.0 * half_x + 2.0 * side, step)
        sy = round_up(2.0 * half_y + 2.0 * side, step)
        side_min = min(sx / 2.0 - half_x, sy / 2.0 - half_y)
    height = part_hi[2] - part_lo[2]
    if keep_lift:
        sz = round_up(part_hi[2] + top, step)
        lift, top_left = lift_now, sz - part_hi[2]
    else:
        sz = round_up(height + top + bottom, step)
        lift, top_left = sz - height - top, top
    return StockSize((sx, sy, sz), top_left, lift, abs(lift - lift_now) > 1e-6, under, side_min)


def describe(result, fmt):
    """Lines for the dialog. fmt(cm) formats a length in the user's units."""
    sx, sy, sz = result.size
    lines = ['Stock: {} x {} x {}'.format(fmt(sx), fmt(sy), fmt(sz)),
             'Least on the sides: {}. On top: {}. Under the part: {}'.format(
                 fmt(result.side_min), fmt(result.top), fmt(result.lift)),
             'PartLift: {}'.format('set to ' + fmt(result.lift) if result.lift_changed else 'unchanged')]
    if not result.lift_ok:
        lines.append('Under the part must be at least {} for this workholding.'.format(fmt(result.lift_needed)))
    return lines
