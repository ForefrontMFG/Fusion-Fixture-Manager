"""Rig: create a fixture file's FM_ joint origins from picked geometry (Fusion side of rigmath)."""

import datetime
import json
import math

import adsk.core
import adsk.fusion

from . import rigmath as rm
from .fusion_ops import ATTR_GROUP, FixtureError, _raw_joint_origins, active_design

SKETCH_PREFIX = 'FM rig '
DOVETAIL_ATTR = 'rig_dovetail'     # on the fixture's design: the sizes Rig measured, for Register


def _vec(p):
    return (p.x, p.y, p.z)


def location(ent):
    """A point (world cm) for a picked face, edge, vertex, sketch point or construction point."""
    face = adsk.fusion.BRepFace.cast(ent)
    if face:
        return _vec(face.centroid)
    edge = adsk.fusion.BRepEdge.cast(ent)
    if edge:
        g = edge.geometry
        if isinstance(g, (adsk.core.Circle3D, adsk.core.Arc3D)):
            return _vec(g.center)
        if isinstance(g, adsk.core.Ellipse3D):
            return _vec(g.center)
        ok, t0, t1 = edge.evaluator.getParameterExtents()
        ok, mid = edge.evaluator.getPointAtParameter((t0 + t1) / 2.0)
        return _vec(mid)
    vertex = adsk.fusion.BRepVertex.cast(ent)
    if vertex:
        return _vec(vertex.geometry)
    sp = adsk.fusion.SketchPoint.cast(ent)
    if sp:
        return _vec(sp.worldGeometry)
    cp = adsk.fusion.ConstructionPoint.cast(ent)
    if cp:
        return _vec(cp.geometry)
    raise FixtureError('Can\'t take a location from a {}.'.format(ent.objectType.split('::')[-1]))


def hole_location(ent, out):
    """The point (world cm) where a picked hole opens onto its seating face, looking along `out`
    (down for studs, up for a plate's receivers). Any wall, chamfer, step or edge of the hole gives
    the same point. Falls back to location() when the pick isn't a round hole in a flat face."""
    out = rm.unit(out)
    g = getattr(ent, 'geometry', None)
    if isinstance(g, (adsk.core.Cylinder, adsk.core.Cone)):
        on_axis, axis = _vec(g.origin), _vec(g.axis)
    elif isinstance(g, (adsk.core.Circle3D, adsk.core.Arc3D)):
        on_axis, axis = _vec(g.center), _vec(g.normal)
    else:
        return location(ent)
    if abs(abs(rm.dot(rm.unit(axis), out)) - 1.0) > 1e-4:
        return location(ent)
    rims = []
    for face in ent.body.faces:
        if not isinstance(face.geometry, adsk.core.Plane):
            continue
        ok, n = face.evaluator.getNormalAtPoint(face.pointOnFace)
        if not ok or rm.dot(_vec(n), out) < 0.9999:
            continue
        rims += [_vec(e.geometry.center) for e in face.edges
                 if isinstance(e.geometry, (adsk.core.Circle3D, adsk.core.Arc3D))]
    return rm.hole_mouth(on_axis, rims, out) or location(ent)


def _outward(face):
    ok, n = face.evaluator.getNormalAtPoint(face.pointOnFace)
    return _vec(n)


def _surface_points(face):
    """Corners and edge middles of every face of the body in the same plane as `face`, facing the
    same way: the dovetail and its clamp slot split a fixture's top into several faces."""
    up, at = _outward(face), _vec(face.pointOnFace)
    out = []
    for f in face.body.faces:
        if not isinstance(f.geometry, adsk.core.Plane):
            continue
        if rm.dot(_outward(f), up) < 0.99999 or abs(rm.dot(rm.sub(_vec(f.pointOnFace), at), up)) > 1e-4:
            continue
        out += [_vec(v.geometry) for v in f.vertices]
        for e in f.edges:
            ok, t0, t1 = e.evaluator.getParameterExtents()
            ok, mid = e.evaluator.getPointAtParameter((t0 + t1) / 2.0)
            out.append(_vec(mid))
    return out


def measure_dovetail(top, flanks, pin=None, studs=()):
    """(measurements, stud points) from the picked faces of a dovetail fixture (see rigmath.dovetail)."""
    top = adsk.fusion.BRepFace.cast(top)
    if top is None or not isinstance(top.geometry, adsk.core.Plane):
        raise rm.RigError('The top must be a flat face.')
    faces = [adsk.fusion.BRepFace.cast(f) for f in flanks]
    if any(f is None or not isinstance(f.geometry, adsk.core.Plane) for f in faces):
        raise rm.RigError('The flanks must be flat angled faces.')
    up = _outward(top)
    points = [hole_location(e, tuple(-v for v in up)) for e in studs]
    found = rm.squares(points, up) if points else []
    m = rm.dovetail(up, _surface_points(top), [(_vec(f.pointOnFace), _outward(f)) for f in faces],
                    hole_location(pin, up) if pin is not None else None, found[0][1] if found else None)
    m['up'] = up
    return m, points


def save_dovetail(design, sizes):
    """Keep the sizes (library 'dovetail' keys, mm) in the fixture file, for Register to start from."""
    design.attributes.add(ATTR_GROUP, DOVETAIL_ATTR, json.dumps(
        dict(sizes, rigged=datetime.datetime.now().isoformat(timespec='seconds'))))


def saved_dovetail(design):
    attr = design.attributes.itemByName(ATTR_GROUP, DOVETAIL_ATTR)
    try:
        return json.loads(attr.value) if attr else None
    except ValueError:
        return None


def up_direction(ent):
    face = adsk.fusion.BRepFace.cast(ent)
    if face and isinstance(face.geometry, adsk.core.Plane):
        ok, n = face.evaluator.getNormalAtPoint(face.pointOnFace)
        return _vec(n)
    plane = adsk.fusion.ConstructionPlane.cast(ent)
    if plane:
        return _vec(plane.geometry.normal)
    raise FixtureError('Up must be a flat face (its outward side is up) or a construction plane.')


def direction(ent):
    edge = adsk.fusion.BRepEdge.cast(ent)
    if edge and isinstance(edge.geometry, adsk.core.Line3D):
        return rm.sub(_vec(edge.endVertex.geometry), _vec(edge.startVertex.geometry))
    axis = adsk.fusion.ConstructionAxis.cast(ent)
    if axis:
        return _vec(axis.geometry.direction)
    line = adsk.fusion.SketchLine.cast(ent)
    if line:
        return rm.sub(_vec(line.worldGeometry.endPoint), _vec(line.worldGeometry.startPoint))
    face = adsk.fusion.BRepFace.cast(ent)
    if face and isinstance(face.geometry, adsk.core.Plane):
        ok, n = face.evaluator.getNormalAtPoint(face.pointOnFace)
        return _vec(n)
    raise FixtureError('X must be a straight edge, a sketch line, a construction axis or a flat face '
                       '(X along its outward side).')


def _frame(jo):
    m = jo.transform
    o, x, _, z = m.getAsCoordinateSystem()
    return _vec(o), _vec(x), _vec(z)


def _matches(jo, origin, x, z, tol=1e-4):
    o2, x2, z2 = _frame(jo)
    return (rm.norm(rm.sub(o2, origin)) < tol and rm.norm(rm.sub(x2, x)) < tol
            and rm.norm(rm.sub(z2, z)) < tol)


def _flat_origin(comp, origin, x):
    """Z-up joint origin: offsets from the component origin, rotated about Z (no helper sketch)."""
    angle = math.atan2(x[1], x[0])
    c, s = math.cos(-angle), math.sin(-angle)
    vi = adsk.core.ValueInput
    ji = comp.jointOrigins.createInput(adsk.fusion.JointGeometry.createByPoint(comp.originConstructionPoint))
    ji.offsetX = vi.createByReal(c * origin[0] - s * origin[1])
    ji.offsetY = vi.createByReal(s * origin[0] + c * origin[1])
    ji.offsetZ = vi.createByReal(origin[2])
    ji.angle = vi.createByReal(angle)
    return comp.jointOrigins.add(ji), None


def _sketched_origin(comp, name, origin, x, z):
    """Any orientation: a small hidden sketch with a Z line and an X line from the origin sets the
    axes. Which way Fusion takes each line isn't fixed, so flip and turn until the frame matches."""
    sk = comp.sketches.add(comp.xYConstructionPlane)
    sk.name = SKETCH_PREFIX + name
    sk.isComputeDeferred = True
    P = lambda v: adsk.core.Point3D.create(*v)
    lines = sk.sketchCurves.sketchLines
    zl = lines.addByTwoPoints(P(origin), P(rm.add(origin, z)))
    xl = lines.addByTwoPoints(zl.startSketchPoint, P(rm.add(origin, x)))
    sk.isComputeDeferred = False
    for line in (zl, xl):
        line.isConstruction = True
    for flip in (False, True):
        for deg in (0, 180, 90, 270):
            ji = comp.jointOrigins.createInput(adsk.fusion.JointGeometry.createByPoint(zl.startSketchPoint))
            ji.zAxisEntity = zl
            ji.xAxisEntity = xl
            ji.isFlipped = flip
            ji.angle = adsk.core.ValueInput.createByString('{} deg'.format(deg))
            try:
                jo = comp.jointOrigins.add(ji)
            except Exception:
                continue
            if _matches(jo, origin, x, z):
                sk.isVisible = False
                return jo, sk
            jo.deleteMe()
    sk.deleteMe()
    raise FixtureError('Fusion would not put {} at the picked orientation.'.format(name))


def _remove_old(comp, name):
    for jo in [j for j in comp.jointOrigins if j.name == name]:
        jo.deleteMe()
    for sk in [s for s in comp.sketches if s.name == SKETCH_PREFIX + name]:
        sk.deleteMe()


def place_origin(comp, name, origin, x, z):
    """Create (or replace) joint origin `name` in comp at origin with axes x / z, all in comp's own
    coordinates. Returns 1 when it needed a helper sketch (Z isn't the file's Z), else 0."""
    _remove_old(comp, name)
    if abs(z[2] - 1.0) < 1e-6:
        jo, sk = _flat_origin(comp, origin, x)
    else:
        jo, sk = _sketched_origin(comp, name, origin, x, z)
    jo.name = name
    if not _matches(jo, origin, x, z):
        raise FixtureError('{} did not land where it was picked.'.format(name))
    return 0 if sk is None else 1


def rig(kind, picks):
    """Create (or replace) the joint origins rigmath.plan() gives for `kind`, in the root
    component of the active design. Returns message lines."""
    doc, design = active_design()
    if design.designType != adsk.fusion.DesignTypes.ParametricDesignType:
        raise FixtureError('Rig needs a parametric design (capture design history is off).')
    root = design.rootComponent
    try:
        plan = rm.plan(kind, picks)
    except rm.RigError as ex:
        raise FixtureError(str(ex))
    # Joint origins with the same name further down the file would make the names ambiguous.
    nested = sorted({name for path, name, _ in _raw_joint_origins(root, None, []) if path} & set(plan))
    made, sketched = [], 0
    for name, (origin, x, z) in sorted(plan.items()):
        sketched += place_origin(root, name, origin, x, z)
        made.append(name)
    msgs = ['Created {} joint origin(s): {}.'.format(len(made), ', '.join(made))]
    if sketched:
        msgs.append('Up isn\'t the file\'s Z, so each of these hangs off a hidden "{}..." sketch. '
                    'Keep those sketches.'.format(SKETCH_PREFIX))
    if nested:
        msgs.append('Also found inside a component: {}. Delete those copies, or Register will see '
                    'two of each.'.format(', '.join(nested)))
    msgs.append('Check the triads (Z up, X as expected), save, then run Register.')
    return msgs
