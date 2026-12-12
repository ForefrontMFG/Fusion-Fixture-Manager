"""Add Stud Pattern: cut four zero-point stud holes (counterbore over a tapped hole, chamfered at
the face) on the corners of a 52 or 96 mm square, and add the matching FM_ZP_<pattern> joint
origin. Fusion side of studmath.

Everything is built in the component that owns the picked face, in that component's own
coordinates, so it works on a fixture file's root bodies and on a stock component in a job.
"""

import adsk.core
import adsk.fusion

from . import rig_ops
from . import rigmath as rm
from . import studmath as st
from .fusion_ops import FixtureError

SKETCH_PREFIX = 'FM studs '
THREAD_TYPE = 'ISO Metric profile'
THREAD_CLASS = '6H'


def _vec(p):
    return (p.x, p.y, p.z)


def _mm(v):
    return adsk.core.ValueInput.createByString('{:g} mm'.format(v))


def _native(face):
    """(native face, its component, matrix from world to that component's coordinates)."""
    occ = face.assemblyContext
    if occ is None:
        return face, face.body.parentComponent, adsk.core.Matrix3D.create()
    inv = occ.transform2.copy()
    inv.invert()
    native = face.nativeObject
    return native, native.body.parentComponent, inv


def _to(m, p, vector=False):
    v = (adsk.core.Vector3D if vector else adsk.core.Point3D).create(*p)
    v.transformBy(m)
    return _vec(v)


def _longest_edge(face):
    best, length = None, 0.0
    for edge in face.edges:
        if isinstance(edge.geometry, adsk.core.Line3D) and edge.length > length:
            best, length = edge, edge.length
    if best is None:
        raise FixtureError('The face has no straight edge to line the pattern up with. Pick an X edge.')
    return best


def plan(face, center_ent=None, x_ent=None, pattern='52', rotation_deg=0.0):
    """{'center', 'normal', 'x', 'corners'} in world coordinates for the picked face."""
    if not isinstance(face.geometry, adsk.core.Plane):
        raise FixtureError('Pick a flat face.')
    _, n = face.evaluator.getNormalAtPoint(face.pointOnFace)
    normal = _vec(n)
    center = rig_ops.location(center_ent) if center_ent is not None else rig_ops.location(face)
    # Put the center on the face plane (a picked point may sit above or below it).
    origin = _vec(face.geometry.origin)
    center = rm.sub(center, rm.scale(rm.unit(normal), rm.dot(rm.sub(center, origin), rm.unit(normal))))
    if x_ent is not None:
        x = rig_ops.direction(x_ent)
    else:
        # The file's X (of the face's component, seen in the world), unless the face is square to it.
        occ = face.assemblyContext
        ax = adsk.core.Vector3D.create(1, 0, 0)
        if occ is not None:
            ax.transformBy(occ.transform2)
        x = _vec(ax)
        if abs(rm.dot(rm.unit(x), rm.unit(normal))) > 0.99:
            x = rig_ops.direction(_longest_edge(face))
    try:
        x = st.turn(x, normal, rotation_deg)
        corners = st.corners(center, normal, x, pattern)
    except (st.StudError, rm.RigError) as ex:
        raise FixtureError(str(ex))
    return {'center': center, 'normal': normal, 'x': x, 'corners': corners}


def _bores(body, corners, radius_cm, tol=1e-4, max_cm=None):
    """The body's cylinder faces whose axis runs through one of the hole centers: of this radius,
    or (radius_cm None) any radius below max_cm."""
    out = []
    for f in body.faces:
        g = f.geometry
        if not isinstance(g, adsk.core.Cylinder):
            continue
        if radius_cm is not None and abs(g.radius - radius_cm) > tol:
            continue
        if radius_cm is None and g.radius > max_cm:
            continue
        a = rm.unit(_vec(g.axis))
        for c in corners:
            d = rm.sub(c, _vec(g.origin))
            off = rm.sub(d, rm.scale(a, rm.dot(d, a)))
            if rm.dot(off, off) < tol * tol:
                out.append(f)
                break
    return out


def _current_body(comp, corners):
    """The component's body with the stud bores in it, as it is now (features replace body objects)."""
    for body in comp.bRepBodies:
        if len(_bores(body, corners, None, max_cm=1e9)) >= 4:
            return body
    raise FixtureError('Lost track of the body after cutting the holes.')


def _on_plane(edge, origin, normal, tol=1e-4):
    """True for an edge that lies on the plane (both ends and its middle)."""
    ev = edge.evaluator
    ok, p0, p1 = ev.getParameterExtents()
    for t in (p0, (p0 + p1) / 2.0, p1):
        ok, p = ev.getPointAtParameter(t)
        if abs(rm.dot(rm.sub(_vec(p), origin), normal)) > tol:
            return False
    return True


def cut(face, result, pattern, spec, add_origin=True):
    """Cut the holes, threads and chamfers and (optionally) add FM_ZP_<pattern>. Returns message lines."""
    problems = st.check(spec)
    if problems:
        raise FixtureError('\n'.join(problems))
    nface, comp, to_comp = _native(face)
    corners = [_to(to_comp, p) for p in result['corners']]
    plane_o = _to(to_comp, result['center'])
    plane_n = rm.unit(_to(to_comp, result['normal'], vector=True))
    feats = comp.features

    sk = comp.sketches.add(nface)
    sk.name = '{}{}'.format(SKETCH_PREFIX, pattern)
    pts = adsk.core.ObjectCollection.create()
    for p in corners:
        pts.add(sk.sketchPoints.add(sk.modelToSketchSpace(adsk.core.Point3D.create(*p))))
    sk.isVisible = False

    hi = feats.holeFeatures.createCounterboreInput(_mm(spec['tap_dia']), _mm(spec['cbore_dia']),
                                                   _mm(spec['cbore_depth']))
    hi.setPositionBySketchPoints(pts)
    hi.setDistanceExtent(_mm(spec['hole_depth']))
    hi.tipAngle = adsk.core.ValueInput.createByString('{:g} deg'.format(spec['tip_angle']))
    try:
        hole = feats.holeFeatures.add(hi)
    except Exception as ex:
        raise FixtureError('Fusion could not cut the stud holes: {}'.format(ex))
    hole.name = 'FM Studs {}'.format(pattern)
    msgs = ['Cut 4 stud holes for the {} mm pattern ({}).'.format(pattern, spec['thread'])]

    body = hole.bodies.item(0)

    # Chamfer where each counterbore meets the mounting face.
    if spec['chamfer'] > 0:
        edges = adsk.core.ObjectCollection.create()
        for f in _bores(body, corners, spec['cbore_dia'] / 20.0):
            for e in f.edges:
                if _on_plane(e, plane_o, plane_n):
                    edges.add(e)
        if edges.count != 4:
            msgs.append('Chamfers not added: found {} counterbore edges at the face instead of 4.'.format(edges.count))
        else:
            ci = feats.chamferFeatures.createInput2()
            ci.chamferEdgeSets.addEqualDistanceChamferEdgeSet(edges, _mm(spec['chamfer']), False)
            try:
                feat = feats.chamferFeatures.add(ci)
                feat.name = 'FM Stud chamfers {}'.format(pattern)
                body = feat.bodies.item(0)
            except Exception as ex:
                msgs.append('Chamfers not added: {}'.format(ex))

    # Thread: on the tap drill bore, from the counterbore floor down to the thread depth.
    bores = _bores(body, corners, spec['tap_dia'] / 20.0)
    if len(bores) != 4:
        msgs.append('Threads not added: found {} tap drill bores instead of 4.'.format(len(bores)))
    else:
        tf = feats.threadFeatures
        try:
            info = tf.createThreadInfo(True, THREAD_TYPE, spec['thread'], THREAD_CLASS)
            faces = adsk.core.ObjectCollection.create()
            for f in bores:
                faces.add(f)
            ti = tf.createInput(faces, info)
            ti.isModeled = False
            ti.isFullLength = False
            ti.threadLength = _mm(spec['thread_depth'] - spec['cbore_depth'])
            # Start at the end of the bore nearest the mounting face (the counterbore floor).
            axis = rm.unit(_vec(bores[0].geometry.axis))
            ti.threadLocation = (adsk.fusion.ThreadLocations.HighEndThreadLocation if rm.dot(axis, plane_n) > 0
                                 else adsk.fusion.ThreadLocations.LowEndThreadLocation)
            tf.add(ti).name = 'FM Stud threads {}'.format(pattern)
        except Exception as ex:
            msgs.append('Threads not added ({} {}): {}'.format(spec['thread'], THREAD_CLASS, ex))

    # Chamfer where the tapped hole meets the counterbore floor, out to thread_chamfer_dia. Done
    # after the thread: Fusion's thread resizes the bore, so measure the bore as it is now.
    if spec.get('thread_chamfer_dia'):
        body = _current_body(comp, corners)
        floor_o = rm.sub(plane_o, rm.scale(plane_n, spec['cbore_depth'] / 10.0))
        edges, radius = adsk.core.ObjectCollection.create(), None
        for f in _bores(body, corners, None, max_cm=spec['cbore_dia'] / 20.0 - 1e-4):
            for e in f.edges:
                if _on_plane(e, floor_o, plane_n):
                    edges.add(e)
                    radius = f.geometry.radius
        size = spec['thread_chamfer_dia'] / 20.0 - (radius or 0.0)
        if edges.count != 4:
            msgs.append('Thread chamfers not added: found {} edges at the counterbore floor instead of 4.'.format(edges.count))
        elif size <= 0:
            msgs.append('Thread chamfers not added: the bore is already {:g} mm.'.format(radius * 20.0))
        else:
            ci = feats.chamferFeatures.createInput2()
            ci.chamferEdgeSets.addEqualDistanceChamferEdgeSet(edges, adsk.core.ValueInput.createByReal(size), False)
            try:
                feats.chamferFeatures.add(ci).name = 'FM Stud thread chamfers {}'.format(pattern)
            except Exception as ex:
                msgs.append('Thread chamfers not added: {}'.format(ex))

    if add_origin:
        center = _to(to_comp, result['center'])
        normal = _to(to_comp, result['normal'], vector=True)
        x = _to(to_comp, result['x'], vector=True)
        o, ox, oz = st.origin_frame(center, normal, x)
        name = 'FM_ZP_' + pattern
        sketched = rig_ops.place_origin(comp, name, o, ox, oz)
        msgs.append('Added {} at the pattern center (Z into the part).'.format(name))
        if sketched:
            msgs.append('The face isn\'t square to the file\'s Z, so {} hangs off a hidden sketch. Keep it.'.format(name))
    return msgs
