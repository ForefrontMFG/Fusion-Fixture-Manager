"""Soft jaw pocket: cut the part's outline into a station's soft jaws. Fusion side; the rules are
in softjawmath.

The part already sits where the station holds it (its stack hangs off the part) and the soft jaws
stand at their cut opening. Entering a grip depth slides the stack (OPnInset) so the part's resting
face lands that far below the jaw tops; then each jaw gets, as named timeline features:

  FM Pocket Floor        construction plane at the pocket floor
  FM Pocket              sketch + cut: the part's outline through the grip, grown by the clearance,
                         with a relief circle at every sharp outside corner, from the floor up
  FM Pocket Relief N     sketch + cut: deeper reliefs for part features below the floor

Running it again replaces them. Sections are taken with temporary bodies (nothing is linked to
the part), so the pocket stays as cut when the part changes: run it again to update.
"""

import math

import adsk.core
import adsk.fusion

from . import fusion_ops as ops
from . import jawmath as jm
from . import softjawmath as sj
from .fusion_ops import FixtureError

PREFIX = 'FM Pocket'
FLOOR_PLANE = 'FM Pocket Floor'
POCKET = 'FM Pocket'
POCKET_CUT = 'FM Pocket Cut'
RELIEF = 'FM Pocket Relief {}'
RELIEF_CUT = 'FM Pocket Relief Cut {}'
PART_ROOT = 'Main Component'
GRIP = jm.GRIP if hasattr(jm, 'GRIP') else 'FM_Grip'
UP_ABOVE_TOP = 0.1   # cm: cut past the jaw tops so no skin is left


def _temp():
    return adsk.fusion.TemporaryBRepManager.get()


def _pt(x, y, z):
    return adsk.core.Point3D.create(x, y, z)


def _xf(m, p):
    q = p.copy()
    q.transformBy(m)
    return q


def _inverse(m):
    i = m.copy()
    i.invert()
    return i


def soft_stations(design):
    """Stations whose jaws are soft jaw blanks."""
    out = []
    for st in ops.stations(design):
        with ops.use_station(st):
            jaws = ops.load_state(design).get('jaws') or {}
        if jaws.get('kind') == jm.KIND_SOFT_JAW:
            out.append(st)
    return out


def inset_param(station):
    return '{}Inset'.format(station)


def _jaws(design, station):
    """[(occurrence proxy, its cuttable body proxy)] for the station's soft jaws."""
    with ops.use_station(station):
        state = ops.load_state(design)
        if (state.get('jaws') or {}).get('kind') != jm.KIND_SOFT_JAW:
            raise FixtureError('{} has no soft jaws. Apply a soft jaw blank there first.'.format(station))
        occs = ops.find_jaw_occurrences(design, state)
    if len(occs) < 2:
        raise FixtureError('Couldn\'t find {}\'s soft jaws (FM Soft Jaw 1 / 2). Apply the station again.'.format(station))
    out = []
    for occ in occs:
        bodies = [b for b in occ.bRepBodies if b.isSolid]
        if not bodies:
            raise FixtureError('Soft jaw "{}" has no solid body.'.format(occ.name))
        out.append((occ, max(bodies, key=lambda b: b.volume)))
    return out


def _part_bodies(design):
    out = []
    for occ in design.rootComponent.occurrences:
        if occ.component.name == PART_ROOT and occ.isLightBulbOn:
            out += [b for b in ops._all_bodies(occ) if b.isVisible]
    return out


class Context(object):
    """Where things are, in the pocket frame (see softjawmath): jaw tops, the held part's bodies
    as temporary copies, its resting face height and every flat face height."""

    def __init__(self, design, station, rest=None):
        self.design, self.station = design, station
        self.jaws = _jaws(design, station)
        occ, _ = self.jaws[0]
        grip = occ.component.jointOrigins.itemByName(GRIP)
        if grip is None:
            raise FixtureError('Soft jaw "{}" has no {} joint origin.'.format(occ.name, GRIP))
        origin, gx, _, gz = grip.createForAssemblyContext(occ).transform.getAsCoordinateSystem()
        temp = _temp()
        jaw_world = [temp.copy(b) for _, b in self.jaws]
        parts_world = [(b, temp.copy(b)) for b in _part_bodies(design)]
        if not parts_world:
            raise FixtureError('No part bodies under {}.'.format(PART_ROOT))
        # Up is the grip's Z, pointed from the jaws toward the part.
        jc = _center(jaw_world)
        pc = _center([t for _, t in parts_world])
        up = gz.copy()
        if (pc.x - jc.x) * up.x + (pc.y - jc.y) * up.y + (pc.z - jc.z) * up.z < 0:
            up.scaleBy(-1)
        # Across = the closing axis: from the first jaw toward the second (a jaw's own X may run
        # along it or across it, depending on how it was rigged).
        c1, c2 = _center([jaw_world[0]]), _center([jaw_world[1]])
        across = adsk.core.Vector3D.create(c2.x - c1.x, c2.y - c1.y, c2.z - c1.z)
        d = across.dotProduct(up)
        across = adsk.core.Vector3D.create(across.x - d * up.x, across.y - d * up.y, across.z - d * up.z)
        if not across.normalize() or across.length < 0.5:
            across = gx.copy()
            d = across.dotProduct(up)
            across = adsk.core.Vector3D.create(across.x - d * up.x, across.y - d * up.y, across.z - d * up.z)
            across.normalize()
        along = across.crossProduct(up)
        self.world_from_p = adsk.core.Matrix3D.create()
        self.world_from_p.setWithCoordinateSystem(origin, along, across, up)
        self.p_from_world = _inverse(self.world_from_p)
        self.up_world = up

        for t in jaw_world:
            temp.transform(t, self.p_from_world)
        self.jaw_top = max(b.boundingBox.maxPoint.z for b in jaw_world)
        lo = [min(b.boundingBox.minPoint.x for b in jaw_world), min(b.boundingBox.minPoint.y for b in jaw_world)]
        hi = [max(b.boundingBox.maxPoint.x for b in jaw_world), max(b.boundingBox.maxPoint.y for b in jaw_world)]
        self.parts = []
        for body, t in parts_world:
            temp.transform(t, self.p_from_world)
            bb = t.boundingBox
            if bb.maxPoint.x < lo[0] or bb.minPoint.x > hi[0] or bb.maxPoint.y < lo[1] or bb.minPoint.y > hi[1]:
                continue   # another part of a multi-part job, not in these jaws
            self.parts.append(t)
        if not self.parts:
            raise FixtureError('No part sits between {}\'s soft jaws.'.format(station))
        self.part_lo = min(b.boundingBox.minPoint.z for b in self.parts)
        self.part_hi = max(b.boundingBox.maxPoint.z for b in self.parts)
        self.face_levels = []
        best = None
        for b in self.parts:
            for f in b.faces:
                n = _normal(f)
                if n is None or not isinstance(f.geometry, adsk.core.Plane):
                    continue
                if abs(n.z) > 0.9998:
                    z = f.pointOnFace.z
                    self.face_levels.append(z)
                    if n.z < 0 and (best is None or f.area > best[0] + 1e-6):
                        best = (f.area, z)
        if rest is not None:
            point, n = rest[0], rest[1].copy()
            n.transformBy(self.p_from_world)
            if n.z > -0.9998:
                raise FixtureError('The resting face must face down into the jaws.')
            self.rest_z = _xf(self.p_from_world, point).z
        elif best is not None:
            self.rest_z = best[1]
        else:
            self.rest_z = self.part_lo
        self.grip_now = self.jaw_top - self.rest_z


def _center(bodies):
    lo = [min(getattr(b.boundingBox.minPoint, a) for b in bodies) for a in 'xyz']
    hi = [max(getattr(b.boundingBox.maxPoint, a) for b in bodies) for a in 'xyz']
    return _pt(*[(l + h) / 2.0 for l, h in zip(lo, hi)])


def _normal(face):
    try:
        ok, n = face.evaluator.getNormalAtPoint(face.pointOnFace)
    except Exception:
        return None
    return n if ok else None


# ------------------------------------------------------------------ grip depth

def rest_of(face):
    """(world point, outward normal) of a picked resting face, or None. The part never moves
    (the station's stack does), so this stays true while the grip depth changes."""
    if face is None:
        return None
    if not isinstance(face.geometry, adsk.core.Plane):
        raise FixtureError('The resting face must be flat.')
    n = _normal(face)
    if n is None:
        raise FixtureError('Couldn\'t read the resting face.')
    return face.pointOnFace, n


def set_grip(design, station, grip_cm, rest=None):
    """Slide the station's stack so the resting face sits grip_cm below the jaw tops. Returns
    (Context after, old inset cm, new inset cm)."""
    ctx = Context(design, station, rest)
    p = design.userParameters.itemByName(inset_param(station))
    old = p.value if p is not None else None
    if abs(ctx.grip_now - grip_cm) < 1e-5:
        return ctx, old, old
    if p is None:
        raise FixtureError('This job has no {} parameter, so the grip depth can\'t be changed. Set the grip '
                           'depth to {:.3f} mm (where the part sits now).'.format(inset_param(station), ctx.grip_now * 10))
    # More inset puts the part deeper; check the response once and correct.
    first = ctx.grip_now
    _set_cm(p, old + (grip_cm - first))
    design.computeAll()
    ctx = Context(design, station, rest)
    moved = ctx.grip_now - first
    if abs(ctx.grip_now - grip_cm) > 1e-5 and abs(moved) > 1e-7:
        slope = moved / (p.value - old)
        _set_cm(p, p.value + (grip_cm - ctx.grip_now) / slope)
        design.computeAll()
        ctx = Context(design, station, rest)
    return ctx, old, p.value


def _set_cm(param, cm):
    param.expression = '{:g} mm'.format(round(cm * 10, 4))


# ------------------------------------------------------------------ outline

def _sections(parts, heights):
    """Wire bodies of the parts' sections at each height (pocket frame)."""
    temp = _temp()
    out = []
    for z in heights:
        plane = adsk.core.Plane.create(_pt(0, 0, z), adsk.core.Vector3D.create(0, 0, 1))
        for b in parts:
            try:
                w = temp.planeIntersection(b, plane)
            except Exception:
                w = None
            if w is not None and w.edges.count:
                out.append(w)
    return out


def corner_reliefs(ctx, rule, floor):
    """Relief circles (center (x, y), r) at the part's sharp outside corners in the grip."""
    circles = []
    for b in ctx.parts:
        for e in b.edges:
            g = e.geometry
            if not isinstance(g, adsk.core.Line3D):
                continue
            p, q = g.startPoint, g.endPoint
            length = p.distanceTo(q)
            if length < 1e-6 or abs(q.z - p.z) / length < 0.9998:
                continue
            if max(p.z, q.z) <= floor + 1e-5 or min(p.z, q.z) >= ctx.jaw_top - 1e-5:
                continue
            m = _pt((p.x + q.x) / 2, (p.y + q.y) / 2, (p.z + q.z) / 2)
            ns = []
            for f in e.faces:
                ok, n = f.evaluator.getNormalAtPoint(m)
                if ok:
                    ns.append((n.x, n.y))
            if len(ns) != 2:
                continue
            res = sj.relief((m.x, m.y), ns[0], ns[1], rule['tool_cm'], rule['clear_along_cm'], rule['clear_closing_cm'],
                            rule.get('overlap_cm', sj.DEFAULTS['overlap_cm']))
            if res is None:
                continue
            bis = sj.bisector(*ns)
            probe = _pt(m.x + bis[0] * 0.002, m.y + bis[1] * 0.002, m.z)
            if b.pointContainment(probe) == adsk.fusion.PointContainment.PointInsidePointContainment:
                continue   # an inside corner of the part (the pocket's own corner is convex there)
            circles.append(res)
    return sj.dedupe(circles)


def plan_counts(ctx, rule):
    floor = ctx.jaw_top - rule['grip_cm']
    corners = len(corner_reliefs(ctx, rule, floor)) if rule['tool_cm'] > 0 else 0
    bands = sj.boss_bands(ctx.face_levels, ctx.part_lo, floor) if rule['boss'] else []
    return corners, len(bands)


# ------------------------------------------------------------------ cutting

def remove(design, station):
    """Delete the station's pocket features (latest first). Returns how many jaws had one."""
    n = 0
    for occ, _ in _jaws(design, station):
        if _remove_from(occ.component):
            n += 1
    return n


def _remove_from(comp):
    found = False
    for coll in (comp.features.extrudeFeatures, comp.sketches, comp.constructionPlanes):
        names = [x.name for x in coll if x.name.startswith(PREFIX)]
        for name in reversed(names):
            item = next((x for x in coll if x.name == name), None)
            if item is not None and item.isValid:
                item.deleteMe()
                found = True
    return found


class _Drawer(object):
    """Draws pocket-frame outlines, flattened onto the floor, into a sketch in a jaw component."""

    def __init__(self, sketch, local_from_p, floor):
        self.sk, self.m, self.floor = sketch, local_from_p, floor

    def p(self, x, y):
        return self.sk.modelToSketchSpace(_xf(self.m, _pt(x, y, self.floor)))

    def wire(self, wire, dx, dy):
        curves = self.sk.sketchCurves
        for e in wire.edges:
            g = e.geometry
            if isinstance(g, adsk.core.Line3D):
                a, b = g.startPoint, g.endPoint
                curves.sketchLines.addByTwoPoints(self.p(a.x + dx, a.y + dy), self.p(b.x + dx, b.y + dy))
            elif isinstance(g, adsk.core.Circle3D):
                c = g.center
                curves.sketchCircles.addByCenterRadius(self.p(c.x + dx, c.y + dy), g.radius)
            else:
                ev = e.evaluator
                ok, t0, t1 = ev.getParameterExtents()
                if isinstance(g, adsk.core.Arc3D):
                    _, a = ev.getPointAtParameter(t0)
                    _, mid = ev.getPointAtParameter((t0 + t1) / 2)
                    _, b = ev.getPointAtParameter(t1)
                    curves.sketchArcs.addByThreePoints(self.p(a.x + dx, a.y + dy), self.p(mid.x + dx, mid.y + dy),
                                                       self.p(b.x + dx, b.y + dy))
                    continue
                pts = adsk.core.ObjectCollection.create()
                n = 24
                for i in range(n + 1):
                    _, q = ev.getPointAtParameter(t0 + (t1 - t0) * i / n)
                    pts.add(self.p(q.x + dx, q.y + dy))
                curves.sketchFittedSplines.add(pts)

    def circle(self, c, r):
        self.sk.sketchCurves.sketchCircles.addByCenterRadius(self.p(c[0], c[1]), r)


def _base_plane(comp, up_local):
    best = None
    for plane in (comp.xYConstructionPlane, comp.xZConstructionPlane, comp.yZConstructionPlane):
        n = plane.geometry.normal
        d = n.dotProduct(up_local)
        if best is None or abs(d) > abs(best[1]):
            best = (plane, d, n)
    if abs(best[1]) < 0.9998:
        raise FixtureError('The soft jaw\'s top isn\'t square to its own axes, so the pocket can\'t be sketched.')
    return best


def _cut(comp, body, sketch, depth_cm, direction_up, up_sign, name):
    profiles = adsk.core.ObjectCollection.create()
    for i in range(sketch.profiles.count):
        profiles.add(sketch.profiles.item(i))
    if not profiles.count:
        return None
    ext = comp.features.extrudeFeatures
    inp = ext.createInput(profiles, adsk.fusion.FeatureOperations.CutFeatureOperation)
    positive = (up_sign > 0) == direction_up
    inp.setOneSideExtent(adsk.fusion.DistanceExtentDefinition.create(adsk.core.ValueInput.createByReal(depth_cm)),
                         adsk.fusion.ExtentDirections.PositiveExtentDirection if positive
                         else adsk.fusion.ExtentDirections.NegativeExtentDirection)
    inp.participantBodies = [body]
    f = ext.add(inp)
    f.name = name
    if f.healthState != adsk.fusion.FeatureHealthStates.HealthyFeatureHealthState and \
            'target' in (f.errorOrWarningMessage or '').lower():
        # Nothing of this outline is in this jaw (e.g. a boss away from the jaws): drop it.
        f.deleteMe()
        sketch.deleteMe()
        return None
    return f


def cut(design, station, rule, rest=None):
    """Set the grip depth, then cut the pocket into every soft jaw of the station. rest: see
    rest_of (None = the part's largest face facing the jaws). Returns message lines."""
    ctx, old, new = set_grip(design, station, rule['grip_cm'], rest)
    msgs = []
    if old is not None and new is not None and abs(new - old) > 1e-6:
        msgs.append('{}: {:.3f} mm -> {:.3f} mm, so the part sits {:.3f} mm deep.'.format(
            inset_param(station), old * 10, new * 10, ctx.grip_now * 10))
    problems = sj.check(rule, ctx.jaw_top, ctx.part_hi)
    if problems:
        raise FixtureError('\n'.join(problems))
    floor = ctx.jaw_top - rule['grip_cm']
    main = _sections(ctx.parts, sj.samples(sj.levels(ctx.face_levels, floor, ctx.jaw_top)))
    if not main:
        raise FixtureError('The part doesn\'t reach into the jaws at this grip depth.')
    circles = corner_reliefs(ctx, rule, floor) if rule['tool_cm'] > 0 else []
    bands = sj.boss_bands(ctx.face_levels, ctx.part_lo, floor) if rule['boss'] else []
    band_wires = [(bottom, _sections(ctx.parts, hs)) for bottom, hs in bands]
    replaced = False
    for occ, _ in ctx.jaws:
        replaced = _remove_from(occ.component) or replaced
    jaws = _jaws(design, station)   # bodies changed when old pockets were removed
    reliefs_cut = set()
    for occ, body_proxy in jaws:
        comp = occ.component
        body = body_proxy.nativeObject or body_proxy
        local_from_world = _inverse(occ.transform2)
        local_from_p = ctx.world_from_p.copy()
        local_from_p.transformBy(local_from_world)
        up_local = ctx.up_world.copy()
        up_local.transformBy(local_from_world)
        base, up_sign, normal = _base_plane(comp, up_local)
        q = _xf(local_from_p, _pt(0, 0, floor))
        offset = q.x * normal.x + q.y * normal.y + q.z * normal.z
        pin = comp.constructionPlanes.createInput()
        pin.setByOffset(base, adsk.core.ValueInput.createByReal(offset))
        plane = comp.constructionPlanes.add(pin)
        plane.name = FLOOR_PLANE
        plane.isLightBulbOn = False

        sk = comp.sketches.add(plane)
        sk.name = POCKET
        sk.isComputeDeferred = True
        dr = _Drawer(sk, local_from_p, floor)
        for dx, dy in sj.shifts(rule['clear_along_cm'], rule['clear_closing_cm']):
            for w in main:
                dr.wire(w, dx, dy)
        for c, r in circles:
            dr.circle(c, r)
        sk.isComputeDeferred = False
        sk.isVisible = False
        _cut(comp, body, sk, ctx.jaw_top - floor + UP_ABOVE_TOP, True, up_sign, POCKET_CUT)

        for n, (bottom, wires) in enumerate(band_wires, 1):
            if not wires:
                continue
            sk2 = comp.sketches.add(plane)
            sk2.name = RELIEF.format(n)
            sk2.isComputeDeferred = True
            dr2 = _Drawer(sk2, local_from_p, floor)
            for dx, dy in sj.shifts(rule['boss_clear_cm'], rule['boss_clear_cm']):
                for w in wires:
                    dr2.wire(w, dx, dy)
            sk2.isComputeDeferred = False
            sk2.isVisible = False
            if _cut(comp, body, sk2, floor - (bottom - rule['boss_extra_cm']), False, up_sign, RELIEF_CUT.format(n)):
                reliefs_cut.add(n)
    msgs.append('{} the pocket in {} soft jaws: {:.3f} mm deep, {} corner relief{}{}.'.format(
        'Recut' if replaced else 'Cut', len(jaws), rule['grip_cm'] * 10, len(circles), '' if len(circles) == 1 else 's',
        ', {} relief depth{} below the floor'.format(len(reliefs_cut), '' if len(reliefs_cut) == 1 else 's')
        if reliefs_cut else ''))
    return msgs
