"""Size Stock: measure the part in the stock's frame and write StockX/Y/Z (Fusion side of stockmath)."""

import math
import re

import adsk.core
import adsk.fusion

from . import jawmath as jm
from . import stockmath as sm
from .fusion_ops import FixtureError, active_design, find_workpiece_origin, use_station

MODEL_COMPONENT = 'Model Component'
ROUND_FEATURE = 'Round Bar'
STOCK_Z_PARAM = 'StockZ'
PART_LIFT_PARAM = 'PartLift'


def _vec(p):
    return (p.x, p.y, p.z)


def _occ_number(occ):
    m = re.search(r':(\d+)$', occ.name)
    return int(m.group(1)) if m else 0


def _part_bodies(occ):
    """Solid, visible bodies of the part slot. Copies of the same component (a pattern making
    several parts for a multi-part setup) count once: only the lowest-numbered copy is measured,
    the one jointed to the stock."""
    out = [b for b in occ.bRepBodies if b.isSolid and b.isVisible]
    first = {}
    for child in occ.childOccurrences:
        try:
            key = child.component.entityToken
        except Exception:
            continue  # broken reference
        if key not in first or _occ_number(child) < _occ_number(first[key]):
            first[key] = child
    for child in sorted(first.values(), key=_occ_number):
        out.extend(_part_bodies(child))
    return out


def model_occurrence(design):
    root = design.rootComponent
    for comp in design.allComponents:
        if comp.name == MODEL_COMPONENT:
            occs = root.allOccurrencesByComponent(comp)
            if occs.count:
                return min((occs.item(i) for i in range(occs.count)), key=_occ_number)
    raise FixtureError('No "{}" in this job. Size Stock works on jobs made from the job template.'.format(
        MODEL_COMPONENT))


def measure(design):
    """Part extents (lo, hi) in the FM_Stock frame (bottom center of the stock, Z up), in cm."""
    with use_station('OP1'):
        stock = find_workpiece_origin(design)
    if stock is None:
        raise FixtureError('No FM_Stock joint origin on the stock.')
    bodies = _part_bodies(model_occurrence(design))
    if not bodies:
        raise FixtureError('Model Component has no part in it yet.')
    frame = stock.transform
    _, xd, yd, _ = frame.getAsCoordinateSystem()
    inv = frame.copy()
    inv.invert()
    corners = []
    for c in box_corners(bodies, xd, yd):
        p = adsk.core.Point3D.create(*c)
        p.transformBy(inv)
        corners.append(_vec(p))
    lo = tuple(min(c[i] for c in corners) for i in range(3))
    hi = tuple(max(c[i] for c in corners) for i in range(3))
    return lo, hi


MESH_TOL_CM = 0.0005   # 5 um: a tessellation sits inside curved faces by at most this


def measure_radius(design):
    """The part's farthest point from the stock's axis (FM_Stock Z), on its real shape, in cm:
    what a round bar has to clear."""
    with use_station('OP1'):
        stock = find_workpiece_origin(design)
    if stock is None:
        raise FixtureError('No FM_Stock joint origin on the stock.')
    inv = stock.transform.copy()
    inv.invert()
    reach = 0.0
    for body in _part_bodies(model_occurrence(design)):
        calc = body.meshManager.createMeshCalculator()
        calc.surfaceTolerance = MESH_TOL_CM
        for p in calc.calculate().nodeCoordinates:
            p.transformBy(inv)
            reach = max(reach, math.hypot(p.x, p.y))
    return reach + MESH_TOL_CM if reach > 0 else None


def box_corners(bodies, xd, yd):
    """World corners of each body's tightest box with sides along xd / yd (Vector3D), so the
    extents along those directions are exact. Falls back to the body's world box."""
    mm = adsk.core.Application.get().measureManager
    corners = []
    for body in bodies:
        try:
            obb = mm.getOrientedBoundingBox(body, xd, yd)
            c = obb.centerPoint
            axes = [(obb.lengthDirection, obb.length), (obb.widthDirection, obb.width),
                    (obb.heightDirection, obb.height)]
            for sx in (-0.5, 0.5):
                for sy in (-0.5, 0.5):
                    for sz in (-0.5, 0.5):
                        p = c.copy()
                        for (d, length), f in zip(axes, (sx, sy, sz)):
                            v = d.copy()
                            v.normalize()
                            v.scaleBy(length * f)
                            p.translateBy(v)
                        corners.append(_vec(p))
        except Exception:
            bb = body.boundingBox
            corners.extend((x, y, z) for x in (bb.minPoint.x, bb.maxPoint.x)
                           for y in (bb.minPoint.y, bb.maxPoint.y)
                           for z in (bb.minPoint.z, bb.maxPoint.z))
    return corners


def _round_item(design):
    tl = design.timeline
    for i in range(tl.count):
        item = tl.item(i)
        if item.name == ROUND_FEATURE:
            return item
    return None


def _config_switch(design):
    """(table, Round Bar suppress column) when a configuration table switches the Round Bar
    feature (the job template's Square / Round rows), else (None, None)."""
    try:
        table = design.configurationTopTable
    except Exception:
        return None, None
    if table is None:
        return None, None
    for i in range(table.columns.count):
        col = table.columns.item(i)
        if isinstance(col, adsk.fusion.ConfigurationSuppressColumn) and col.title == ROUND_FEATURE:
            return table, col
    return table, None


def current_shape(design):
    """Round bar when the template's "Round Bar" feature is active, else box."""
    item = _round_item(design)
    if item is None:
        return sm.SHAPE_BOX
    return sm.SHAPE_BOX if item.isSuppressed else sm.SHAPE_ROUND


def set_shape(design, shape):
    """Make the stock a box or a round bar. With the template's configuration table this
    activates the row that suppresses (Square) or keeps (Round) the Round Bar feature, so the
    sizes written next land in that row; without one it suppresses the feature directly.
    Returns message lines."""
    want_round = shape == sm.SHAPE_ROUND
    item = _round_item(design)
    if item is None:
        if want_round:
            raise FixtureError('This job has no "{}" feature, so the stock can\'t be made round. Size it as a '
                               'box, or add the job template\'s Round Bar fillet.'.format(ROUND_FEATURE))
        return []
    if (not item.isSuppressed) == want_round:
        return []
    table, col = _config_switch(design)
    if col is not None:
        rows = [table.rows.item(i) for i in range(table.rows.count)]
        match = [r for r in rows if r.getCellByColumnId(col.id).isSuppressed != want_round]
        named = [r for r in match if r.name.lower() == ('round' if want_round else 'square')]
        row = (named or match or [None])[0]
        if row is not None:
            row.activate()
            return ['Configuration: {} (stock is a {}).'.format(row.name, 'round bar' if want_round else 'box')]
    item.isSuppressed = not want_round
    return ['Stock is now a {}.'.format('round bar' if want_round else 'box')]


def check_params(design):
    missing = [n for n in (jm.STOCK_X_PARAM, jm.STOCK_Y_PARAM, STOCK_Z_PARAM)
               if design.userParameters.itemByName(n) is None]
    if missing:
        raise FixtureError('This job has no {} parameter(s). Size Stock writes the job template\'s '
                           'stock parameters.'.format(', '.join(missing)))


def plan(rule, shape=None, under=None):
    """(design, StockSize) for the active job. Raises FixtureError with what's wrong."""
    _, design = active_design()
    check_params(design)
    lo, hi = measure(design)
    try:
        shape = shape or current_shape(design)
        radius = measure_radius(design) if shape == sm.SHAPE_ROUND else None
        return design, sm.size(lo, hi, rule, shape, under, radius=radius)
    except sm.StockError as ex:
        raise FixtureError(str(ex))


def write(design, result):
    """Write the plain sizes into StockX/Y/Z, and PartLift when it changes. Returns message lines."""
    um = design.unitsManager
    msgs = []
    for name, value in zip((jm.STOCK_X_PARAM, jm.STOCK_Y_PARAM, STOCK_Z_PARAM), result.size):
        p = design.userParameters.itemByName(name)
        old = p.expression
        p.expression = _length_text(um, value, p.unit)
        msgs.append('{}: {} -> {}'.format(name, old, p.expression))
    if result.lift_changed:
        p = design.userParameters.itemByName(PART_LIFT_PARAM)
        if p is None:
            msgs.append('No {} parameter: the part was not moved. Add it to the "Part in Stock" '
                        'joint offset, or tick Keep PartLift.'.format(PART_LIFT_PARAM))
        else:
            old = p.expression
            p.expression = _length_text(um, result.lift, p.unit)
            msgs.append('{}: {} -> {}'.format(PART_LIFT_PARAM, old, p.expression))
    return msgs


def _length_text(um, cm, unit):
    unit = unit or um.defaultLengthUnits
    return '{} {}'.format('{:.4f}'.format(um.convert(cm, 'cm', unit)).rstrip('0').rstrip('.'), unit)
