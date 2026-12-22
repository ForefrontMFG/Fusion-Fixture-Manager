"""Dovetail stock: build the dovetailed stock in its own component inside the job's Main Stock,
driven by the Dovetail* parameters (see dovetailmath). Fusion side.

The raw stock body stays as it is (OP1's stock). Next to it, a hidden component "FM Dovetail
Stock" (inside Main Stock, so it moves and patterns with it) holds the stock as OP1 leaves it: the land, the dovetail and the pin slot, full length along X. It
goes into OP1's model, so OP1 machines the dovetail and OP2 (stock from the previous setup)
starts from the dovetailed stock. FM_OP2 is moved onto the mounting surface (OP2Inset) and along
X by DovetailShift, so OP2 mounts by the land with the pin in its slot.

Everything is parametric: the profile sketch is dimensioned with the parameters, so changing
StockX/Y/Z, OP2Inset or any Dovetail* parameter updates the body.

On a round bar the same profile is drawn on a block wider than the bar, then trimmed to the bar, so
every cut runs out to the bar's edge.
"""

import math

import adsk.core
import adsk.fusion

from . import dovetailmath as dm
from . import fusion_ops as ops
from .fusion_ops import FixtureError

STOCK_COMPONENT = 'Main Stock'
COMPONENT = 'FM Dovetail Stock'
BODY_NAME = 'FM Dovetail Stock'
PROFILE_SKETCH = 'FM Dovetail Profile'
SLOT_SKETCH = 'FM Dovetail Pin Slot'
BODY_FEATURE = 'FM Dovetail'
SLOT_FEATURE = 'FM Dovetail Slot Cut'
FILLET_FEATURE = 'FM Dovetail Cutter Radius'
SLOT_FILLET_FEATURE = 'FM Dovetail Slot Radius'
ROUND_SKETCH = 'FM Dovetail Bar Outline'   # not the feature's name: Fusion would rename one of them
ROUND_FEATURE = 'FM Dovetail Round Bar'      # only on round bar: trims the block to the bar
OP2_ORIGIN = 'FM_OP2'
INSET_PARAM = 'OP2Inset'
FEATURES = (BODY_FEATURE, FILLET_FEATURE, SLOT_FEATURE, SLOT_FILLET_FEATURE)
# The throat wall (dm.throat) as sketch expressions: its distance out from the centre, and its top.
WALL_Y_EXPR = 'DovetailWidth / 2 + DovetailToolRadius / tan(DovetailAngle / 2) - DovetailToolRadius'
WALL_Z_EXPR = 'StockZ - OP2Inset + 2 * DovetailToolRadius / ( 1 + tan(DovetailAngle / 2) )'


def _vi(expr):
    return adsk.core.ValueInput.createByString(expr)


def stock_component(design):
    comps = [c for c in design.allComponents if c.name == STOCK_COMPONENT]
    if not comps:
        raise FixtureError('No "{}" component in this job. Dovetail stock works on jobs made from the job '
                           'template.'.format(STOCK_COMPONENT))
    return comps[0]


def ensure_params(design):
    """Create the Dovetail* parameters that are missing (with their defaults). Returns the names made."""
    made = []
    ups = design.userParameters
    for name, expr, unit, comment in dm.PARAMS:
        if ups.itemByName(name) is None:
            ups.add(name, _vi(expr), unit, comment)
            made.append(name)
    if ups.itemByName(INSET_PARAM) is None:
        ups.add(INSET_PARAM, _vi('3 mm'), 'mm', 'Stock above the OP2 mount point')
        made.append(INSET_PARAM)
    return made


def ensure_params_msgs(design):
    made = ensure_params(design)
    return ['Added parameters: {}.'.format(', '.join(made))] if made else []


def values(design):
    """name -> value (cm or radians) of the Dovetail* parameters that exist."""
    out = {}
    for name in dm.NAMES:
        p = design.userParameters.itemByName(name)
        if p is not None:
            out[name] = p.value
    return out


def _feature(comp, name):
    if comp is None:
        return None
    for f in comp.features:
        if f.name == name:
            return f
    return None


def dovetail_component(design, create=False):
    """The FM Dovetail Stock component inside Main Stock (made, empty, when create is set)."""
    stock = stock_component(design)
    for o in stock.occurrences:
        if o.component.name == COMPONENT:
            return o.component
    if not create:
        return None
    occ = stock.occurrences.addNewComponent(adsk.core.Matrix3D.create())
    occ.component.name = COMPONENT
    return occ.component


def occurrence(design):
    """The dovetail component's occurrence in the job (the first copy when Main Stock is patterned)."""
    occs = [o for o in design.rootComponent.allOccurrences if o.component.name == COMPONENT]
    return occs[0] if occs else None


def is_built(design):
    f = _feature(dovetail_component(design), BODY_FEATURE) or _feature(stock_component(design), BODY_FEATURE)
    return f is not None and not f.timelineObject.isSuppressed


def has_features(design):
    return _feature(dovetail_component(design), BODY_FEATURE) is not None


def is_round(design):
    """True when the dovetail stock was built for a round bar."""
    return _feature(dovetail_component(design), ROUND_FEATURE) is not None


def _has_legacy(design):
    """Built by an older version: the features sit in Main Stock itself."""
    return _feature(stock_component(design), BODY_FEATURE) is not None


def body(design):
    comp = dovetail_component(design)
    if comp is None:
        return None
    for b in comp.bRepBodies:
        if b.name == BODY_NAME:
            return b
    return None


# ------------------------------------------------------------------ sketch helpers

class _Sk(object):
    """Draw in model (component) coordinates on a sketch and dimension points from the sketch origin
    with parameter expressions, whichever way the sketch's own axes lie."""

    def __init__(self, sketch, h_axis, v_axis):
        self.sk = sketch
        # Which sketch axis carries the model's h_axis / v_axis direction (0 = x, 1 = y).
        o = sketch.modelToSketchSpace(adsk.core.Point3D.create(0, 0, 0))
        def which(axis):
            p = sketch.modelToSketchSpace(adsk.core.Point3D.create(*axis))
            dx, dy = abs(p.x - o.x), abs(p.y - o.y)
            return 0 if dx > dy else 1
        self.h, self.v = which(h_axis), which(v_axis)
        self.h_axis, self.v_axis = h_axis, v_axis

    def pt(self, a, b):
        """Sketch-space point for model coordinates a along h_axis, b along v_axis."""
        m = [0.0, 0.0, 0.0]
        for i in range(3):
            m[i] = a * self.h_axis[i] + b * self.v_axis[i]
        return self.sk.modelToSketchSpace(adsk.core.Point3D.create(*m))

    def line(self, p, q):
        lines = self.sk.sketchCurves.sketchLines
        return lines.addByTwoPoints(p, q)

    def _orient(self, model_dir):
        sketch_axis = self.h if model_dir == 'h' else self.v
        T = adsk.fusion.DimensionOrientations
        return T.HorizontalDimensionOrientation if sketch_axis == 0 else T.VerticalDimensionOrientation

    def dim(self, point, model_dir, expr):
        """Distance from the sketch origin to point along the model's h or v direction = expr."""
        g = point.geometry
        o = self.sk.originPoint.geometry
        text = adsk.core.Point3D.create((g.x + o.x) / 2.0 + 0.2, (g.y + o.y) / 2.0 + 0.2, 0)
        d = self.sk.sketchDimensions.addDistanceDimension(self.sk.originPoint, point, self._orient(model_dir), text)
        d.parameter.expression = expr
        return d

    def hv(self, line, model_dir):
        """Line along the model's h or v direction."""
        gc = self.sk.geometricConstraints
        sketch_axis = self.h if model_dir == 'h' else self.v
        (gc.addHorizontal if sketch_axis == 0 else gc.addVertical)(line)


def _profile_sketch(comp, design, round_bar=False):
    """The dovetailed cross-section on the stock's YZ plane: Y across, Z up from the stock bottom.
    Straight lines only; every corner is dimensioned from the origin with parameter expressions.
    Each throat corner is a short vertical wall up from the land (dm.throat); the cutter's radius
    between that wall and the flank is a fillet feature afterwards. round_bar: the block reaches
    past both the bar and the land, so the trim to the bar decides where the cuts end."""
    P = lambda name: design.userParameters.itemByName(name).value
    sy, sz, inset = P('StockY'), P('StockZ'), P(INSET_PARAM)
    W, H, A, T = P('DovetailWidth'), P('DovetailHeight'), P('DovetailAngle'), P('DovetailTop')
    L, rel = P('DovetailLand'), P('DovetailRelief')
    M = sz - inset
    fz = M + (T - W) / 2.0 * math.tan(A)
    out, up, _ = dm.throat(P('DovetailToolRadius'), A)
    if round_bar:
        sy += L
    E = {'Y': 'StockY / 2 + DovetailLand / 2' if round_bar else 'StockY / 2', 'L': 'DovetailLand / 2', 'W': 'DovetailWidth / 2', 'T': 'DovetailTop / 2',
         'WV': WALL_Y_EXPR, 'WZ': WALL_Z_EXPR,
         'Mlow': 'StockZ - OP2Inset - DovetailRelief', 'M': 'StockZ - OP2Inset',
         'FZ': 'StockZ - OP2Inset + ( DovetailTop - DovetailWidth ) / 2 * tan(DovetailAngle)',
         'TOP': 'StockZ - OP2Inset + DovetailHeight'}
    # One side, from the bottom corner up to the top corner: (y, z, y expr, z expr).
    throat = [(W / 2 + out, M, 'WV', 'M'), (W / 2 + out, M + up, 'WV', 'WZ')] if out > 1e-7 else [(W / 2, M, 'W', 'M')]
    half = ([(sy / 2, 0.0, 'Y', None), (sy / 2, M - rel, 'Y', 'Mlow'), (L / 2, M - rel, 'L', 'Mlow'), (L / 2, M, 'L', 'M')]
            + throat + [(T / 2, fz, 'T', 'FZ'), (T / 2, M + H, 'T', 'TOP')])
    ring = half + [(-y, z, ey, ez) for (y, z, ey, ez) in reversed(half)]

    sk = comp.sketches.add(comp.yZConstructionPlane)
    sk.name = PROFILE_SKETCH
    s = _Sk(sk, (0, 1, 0), (0, 0, 1))
    sk.isComputeDeferred = True
    pts = [s.pt(y, z) for (y, z, _, _) in ring]
    lines = []
    for i in range(len(pts)):
        start = lines[-1].endSketchPoint if lines else pts[0]
        end = lines[0].startSketchPoint if i == len(pts) - 1 else pts[i + 1]
        lines.append(s.line(start, end))
    sk.isComputeDeferred = False
    # The bottom edge (last line, from -Y back to +Y) lies on the sketch's horizontal through the origin.
    bottom = lines[-1]
    s.hv(bottom, 'h')
    sk.geometricConstraints.addCoincident(sk.originPoint, bottom)
    for i, (_, _, ey, ez) in enumerate(ring):
        point = lines[i].startSketchPoint
        for kind, expr in (('h', E[ey]), ('v', E[ez] if ez else None)):
            if expr is None:
                continue
            try:
                s.dim(point, kind, expr)
            except RuntimeError:
                # Fusion refuses a second distance along the same direction as the previous corner:
                # make the edge between them straight along the other direction instead.
                try:
                    s.hv(lines[i - 1], 'v' if kind == 'h' else 'h')
                except RuntimeError:
                    pass
    sk.isVisible = False
    return sk


def _throat_edges(b, design):
    """The two edges where the throat walls meet the flanks (along X, see dm.throat)."""
    P = lambda name: design.userParameters.itemByName(name).value
    out, up, _ = dm.throat(P('DovetailToolRadius'), P('DovetailAngle'))
    M = P('StockZ') - P(INSET_PARAM) + up
    W = P('DovetailWidth') + 2.0 * out
    out = []
    for e in b.edges:
        g = e.geometry
        if not isinstance(g, adsk.core.Line3D):
            continue
        p, q = g.startPoint, g.endPoint
        if abs(p.y - q.y) > 1e-6 or abs(p.z - q.z) > 1e-6:
            continue
        if abs(p.z - M) < 1e-5 and abs(abs(p.y) - W / 2.0) < 1e-5:
            out.append(e)
    return out


def _slot_corners(design):
    """(x, y) cm of the slot's four vertical corners to round: wall/flare right and left, then
    flare/dovetail edge right and left."""
    P = lambda name: design.userParameters.itemByName(name).value
    xc = P('DovetailPinOffset') + P('DovetailShift')
    r = P('DovetailPinDia') / 2.0
    edge = -P('DovetailTop') / 2.0
    yw = edge + P('DovetailFlareDepth')
    dx = P('DovetailFlareDepth') / math.tan(P('DovetailFlareAngle'))
    return [(xc + r, yw), (xc - r, yw), (xc + r + dx, edge), (xc - r - dx, edge)]


def _slot_sketch(comp):
    """The pin slot outline on the stock's XY plane: in from -Y, flared at the entry, half round end."""
    design = comp.parentDesign
    P = lambda name: design.userParameters.itemByName(name).value
    sy = P('StockY')
    xc = P('DovetailPinOffset') + P('DovetailShift')
    r, ye = P('DovetailPinDia') / 2.0, P('DovetailSlotEnd')
    (wr, wl, fr, fl) = _slot_corners(design)
    y0 = -sy / 2.0 - 0.1
    X = 'DovetailPinOffset + DovetailShift'
    R = 'DovetailPinDia / 2'
    DX = 'DovetailFlareDepth / tan(DovetailFlareAngle)'
    E = {'xr': '{} + {}'.format(X, R), 'xl': '{} - {}'.format(X, R),
         'fr': '{} + {} + {}'.format(X, R, DX), 'fl': '{} - {} - {}'.format(X, R, DX),
         'yw': 'DovetailTop / 2 - DovetailFlareDepth', 'ye': 'DovetailTop / 2', 'y0': 'StockY / 2 + 1 mm'}
    # Open chain from the right wall top, down the right side, across the bottom, up the left side.
    chain = [(wr[0], ye, 'xr', None), (wr[0], wr[1], 'xr', 'yw'), (fr[0], fr[1], 'fr', 'ye'),
             (fr[0], y0, 'fr', 'y0'), (fl[0], y0, 'fl', 'y0'), (fl[0], fl[1], 'fl', 'ye'),
             (wl[0], wl[1], 'xl', 'yw'), (wl[0], ye, 'xl', None)]
    sk = comp.sketches.add(comp.xYConstructionPlane)
    sk.name = SLOT_SKETCH
    s = _Sk(sk, (1, 0, 0), (0, 1, 0))
    sk.isComputeDeferred = True
    arc = sk.sketchCurves.sketchArcs.addByThreePoints(s.pt(xc + r, ye), s.pt(xc, ye + r), s.pt(xc - r, ye))
    ends = [arc.startSketchPoint, arc.endSketchPoint]
    right_end = min(ends, key=lambda q: q.geometry.distanceTo(s.pt(xc + r, ye)))
    left_end = ends[1] if right_end is ends[0] else ends[0]
    lines = []
    prev = right_end
    for i, (x, y, _, _) in enumerate(chain[1:], 1):
        end = left_end if i == len(chain) - 1 else s.pt(x, y)
        ln = s.line(prev, end)
        lines.append(ln)
        prev = ln.endSketchPoint
    sk.isComputeDeferred = False
    gc = sk.geometricConstraints
    c = arc.centerSketchPoint.geometry
    steps = [lambda: s.dim(arc.centerSketchPoint, 'h', X),
             lambda: s.dim(arc.centerSketchPoint, 'v', 'DovetailSlotEnd'),
             lambda: setattr(sk.sketchDimensions.addRadialDimension(
                 arc, adsk.core.Point3D.create(c.x + r * 2, c.y + r * 2, 0)).parameter, 'expression', R),
             lambda: s.hv(lines[0], 'v'), lambda: s.hv(lines[-1], 'v'),
             lambda: gc.addTangent(arc, lines[0]), lambda: gc.addTangent(arc, lines[-1]),
             lambda: s.hv(lines[2], 'v'), lambda: s.hv(lines[4], 'v'), lambda: s.hv(lines[3], 'h')]
    for i, (_, _, ex, ey) in enumerate(chain[1:-1], 1):
        point = lines[i - 1].endSketchPoint
        steps.append(lambda point=point, ex=ex: s.dim(point, 'h', E[ex]))
        if ey:
            steps.append(lambda point=point, ey=ey: s.dim(point, 'v', E[ey]))
    for step in steps:
        try:
            step()
        except RuntimeError:
            pass   # already fixed by another constraint
    sk.isVisible = False
    return sk


def _slot_edges(b, design):
    """The slot's vertical corner edges (see _slot_corners)."""
    out = []
    for x, y in _slot_corners(design):
        for e in b.edges:
            g = e.geometry
            if not isinstance(g, adsk.core.Line3D):
                continue
            p, q = g.startPoint, g.endPoint
            if abs(p.x - q.x) > 1e-5 or abs(p.y - q.y) > 1e-5:
                continue
            if abs(p.x - x) < 1e-4 and abs(p.y - y) < 1e-4:
                out.append(e)
                break
    return out


def _old_throat(comp, design):
    """True if the profile was drawn before the throat walls: the flank ran straight into the land
    (14 lines; with the walls it has 16)."""
    sk = comp.sketches.itemByName(PROFILE_SKETCH)
    r = design.userParameters.itemByName('DovetailToolRadius')
    if sk is None or r is None or r.value <= 1e-6:
        return False
    return sk.sketchCurves.sketchLines.count == 14


def _trim_to_bar(comp, b):
    """Keep only what lies inside the round bar (StockX across, centred on the stock's axis)."""
    sk = comp.sketches.add(comp.xYConstructionPlane)
    sk.name = ROUND_SKETCH
    r = comp.parentDesign.userParameters.itemByName('StockX').value / 2.0
    centre = sk.modelToSketchSpace(adsk.core.Point3D.create(0, 0, 0))
    circle = sk.sketchCurves.sketchCircles.addByCenterRadius(centre, r)
    if circle.centerSketchPoint != sk.originPoint:
        try:
            sk.geometricConstraints.addCoincident(circle.centerSketchPoint, sk.originPoint)
        except RuntimeError:
            pass   # already fixed there
    sk.sketchDimensions.addDiameterDimension(
        circle, adsk.core.Point3D.create(centre.x + r, centre.y + r, 0)).parameter.expression = 'StockX'
    feats = comp.features.extrudeFeatures
    ei = feats.createInput(_one_profile(sk), adsk.fusion.FeatureOperations.IntersectFeatureOperation)
    ei.setOneSideExtent(adsk.fusion.DistanceExtentDefinition.create(_vi('StockZ')),
                        adsk.fusion.ExtentDirections.PositiveExtentDirection)
    ei.participantBodies = [b]
    feats.add(ei).name = ROUND_FEATURE
    sk.isVisible = False


def _one_profile(sk):
    if sk.profiles.count != 1:
        raise FixtureError('The {} sketch has {} profiles instead of 1.'.format(sk.name, sk.profiles.count))
    return sk.profiles.item(0)


# ------------------------------------------------------------------ build / switch

def build(design, round_bar=False):
    """Create the dovetail features (or unsuppress them), on a block or a round bar. Returns
    message lines."""
    msgs = ensure_params_msgs(design)
    if _has_legacy(design):
        _drop_from_models(design.parentDocument)
        _remove_from(stock_component(design))
        msgs.append('Moved the dovetail stock out of Main Stock\'s bodies into its own component, {}.'.format(COMPONENT))
    comp = dovetail_component(design, create=True)
    if has_features(design) and any(_feature(comp, n) is None for n in FEATURES):
        _remove_from(comp)
        msgs.append('Rebuilt the dovetail stock with the current pin slot shape.')
    elif has_features(design) and _old_throat(comp, design):
        _remove_from(comp)
        msgs.append('Rebuilt the dovetail stock with the throat corners as a radius over a short wall '
                    '(check any OP1 selections on the dovetail).')
    elif has_features(design) and is_round(design) != round_bar:
        _remove_from(comp)
        msgs.append('Rebuilt the dovetail stock for {} (check any OP1 selections on the dovetail).'.format(
            'round bar' if round_bar else 'a box'))
    if has_features(design):
        _set_suppressed(design, False)
        msgs.append('Dovetail stock switched on.')
    else:
        feats = comp.features
        sk = _profile_sketch(comp, design, round_bar)
        ei = feats.extrudeFeatures.createInput(_one_profile(sk), adsk.fusion.FeatureOperations.NewBodyFeatureOperation)
        ei.setSymmetricExtent(_vi('StockX + DovetailLand' if round_bar else 'StockX'), True)
        ext = feats.extrudeFeatures.add(ei)
        ext.name = BODY_FEATURE
        b = ext.bodies.item(0)
        b.name = BODY_NAME
        edges = _throat_edges(b, design)
        if design.userParameters.itemByName('DovetailToolRadius').value <= 1e-6:
            pass
        elif len(edges) == 2:
            coll = adsk.core.ObjectCollection.create()
            for e in edges:
                coll.add(e)
            fi = feats.filletFeatures.createInput()
            fi.edgeSetInputs.addConstantRadiusEdgeSet(coll, _vi('DovetailToolRadius'), False)
            fil = feats.filletFeatures.add(fi)
            fil.name = FILLET_FEATURE
        else:
            msgs.append('Cutter radius not added: found {} throat edges.'.format(len(edges)))
        sk2 = _slot_sketch(comp)
        ci = feats.extrudeFeatures.createInput(_one_profile(sk2), adsk.fusion.FeatureOperations.CutFeatureOperation)
        ci.startExtent = adsk.fusion.OffsetStartDefinition.create(_vi('StockZ - OP2Inset'))
        ci.setOneSideExtent(adsk.fusion.DistanceExtentDefinition.create(_vi('OP2Inset')),
                            adsk.fusion.ExtentDirections.PositiveExtentDirection)
        ci.participantBodies = [b]
        cut = feats.extrudeFeatures.add(ci)
        cut.name = SLOT_FEATURE
        b = body(design)
        edges = _slot_edges(b, design)
        if edges and design.userParameters.itemByName('DovetailSlotRadius').value > 1e-6:
            coll = adsk.core.ObjectCollection.create()
            for e in edges:
                coll.add(e)
            fi = feats.filletFeatures.createInput()
            fi.edgeSetInputs.addConstantRadiusEdgeSet(coll, _vi('DovetailSlotRadius'), True)
            sf = feats.filletFeatures.add(fi)
            sf.name = SLOT_FILLET_FEATURE
            if len(edges) < 4:
                msgs.append('Pin slot: rounded {} of its 4 corners.'.format(len(edges)))
        else:
            msgs.append('Pin slot corners not rounded: found no corner edges.')
        if round_bar:
            _trim_to_bar(comp, body(design))
        occ = occurrence(design)
        if occ is not None:
            occ.isLightBulbOn = False
        msgs.append('Built the dovetailed stock in its own component, {} (hidden), inside {}.'.format(
            COMPONENT, STOCK_COMPONENT))
    _move_op2(stock_component(design), True)
    return msgs


def remove(design):
    """Delete the dovetail features and sketches (latest first)."""
    _remove_from(dovetail_component(design))
    _remove_from(stock_component(design))


def _remove_from(comp):
    if comp is None:
        return
    names = [f.name for f in comp.features if f.name in FEATURES or f.name.startswith(BODY_FEATURE)]
    for name in reversed(names):
        f = _feature(comp, name)
        if f is not None and f.isValid:
            f.deleteMe()
    for name in (ROUND_SKETCH, SLOT_SKETCH, PROFILE_SKETCH):
        sk = comp.sketches.itemByName(name)
        if sk is not None:
            sk.deleteMe()


def switch_off(design):
    """Suppress the dovetail features (box or round stock again). Returns message lines."""
    try:
        if not has_features(design) and not _has_legacy(design):
            return []
    except FixtureError:
        return []                             # no Main Stock: nothing to switch off
    _set_suppressed(design, True)
    _move_op2(stock_component(design), False)
    return ['Dovetail stock switched off (its features are suppressed).']


def _set_suppressed(design, value):
    for comp in (dovetail_component(design), stock_component(design)):
        for name in FEATURES + (ROUND_FEATURE,):
            f = _feature(comp, name)
            if f is not None and f.timelineObject.isSuppressed != value:
                f.timelineObject.isSuppressed = value


def _move_op2(comp, dovetail):
    jo = comp.jointOrigins.itemByName(OP2_ORIGIN)
    if jo is not None:
        jo.offsetX.expression = 'DovetailShift' if dovetail else '0 mm'


def apply_fixture_dims(design, dims_mm):
    """Copy a dovetail fixture's sizes (library 'dovetail' dict, mm) into the job's parameters."""
    ensure_params(design)
    msgs = []
    for key, name, label in dm.FIXTURE_KEYS:
        if dims_mm.get(key) is None:
            continue
        p = design.userParameters.itemByName(name)
        new = '{:g} mm'.format(dims_mm[key])
        if p.expression != new:
            msgs.append('{}: {} -> {}'.format(name, p.expression, new))
            p.expression = new
    return msgs


def _op1_setups(doc):
    cam = ops._cam_of(doc)
    if cam is None:
        return []
    with ops.use_station('OP1'):
        return list(ops._station_setups(cam))


def _drop_from_models(doc):
    """Take the old dovetail body (a body in Main Stock) out of OP1's models before it is deleted."""
    for st in _op1_setups(doc):
        p = st.parameters.itemByName('job_model')
        items = list(p.value.value)
        keep = [i for i in items if not (isinstance(i, adsk.fusion.BRepBody) and i.name == BODY_NAME)]
        if len(keep) != len(items):
            p.value.value = keep


def add_to_op1_model(doc, design):
    """Put the dovetail component into OP1's setups' model, so OP1 machines the dovetail."""
    occ = occurrence(design)
    if occ is None:
        return []
    msgs = []
    for st in _op1_setups(doc):
        p = st.parameters.itemByName('job_model')
        items = list(p.value.value)
        if any(isinstance(i, adsk.fusion.Occurrence) and i.component.name == COMPONENT for i in items):
            continue
        p.value.value = items + [occ]
        msgs.append('Added {} to the model of setup "{}".'.format(COMPONENT, st.name))
    return msgs
