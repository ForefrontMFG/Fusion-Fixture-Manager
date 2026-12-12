"""Orient Part: turn the part in Model Component so a picked face sits down (or faces up) and a
picked edge runs along the stock's X, with its bottom center on FM_Part. Fusion side of
orientmath.

The part is held by a rigid joint ("FM Part") from the picked face to FM_Part, with the angle and
offsets measured to land it exactly; so it follows Model Component (and PartLift) like a hand-made
joint. A moved-and-grounded occurrence doesn't: Fusion keeps a scripted move in world space, and
grounding it snaps it back. Joints that held the part before are removed.
"""

import math
import re

import adsk.core
import adsk.fusion

from . import orientmath as om
from . import rig_ops
from . import rigmath as rm
from . import stock_ops
from .fusion_ops import FixtureError

PART_ORIGIN = 'FM_Part'


def _vec(p):
    return (p.x, p.y, p.z)


def _number(occ):
    m = re.search(r':(\d+)$', occ.name)
    return int(m.group(1)) if m else 0


def find_part(design):
    """(Model Component occurrence, the part's occurrence in it (native), the part as a proxy).
    Copies made by a component pattern follow the first one, so only the lowest-numbered
    occurrence is moved."""
    model = stock_ops.model_occurrence(design)
    comp = model.component
    occs = []
    for i in range(comp.occurrences.count):
        occ = comp.occurrences.item(i)
        try:
            occ.component.name
        except Exception:
            continue  # broken reference
        occs.append(occ)
    if not occs:
        raise FixtureError('Model Component has no part in it. Activate Model Component and insert the '
                           'part into it (Insert into Current Design) first.')
    native = min(occs, key=_number)
    return model, native, native.createForAssemblyContext(model)


def _part_origin(model):
    jo = model.component.jointOrigins.itemByName(PART_ORIGIN)
    if jo is None:
        raise FixtureError('Model Component has no {} joint origin. Orient Part works on jobs made from '
                           'the job template.'.format(PART_ORIGIN))
    return jo.createForAssemblyContext(model)


def on_part(ent, part):
    """True when a picked face or edge belongs to the part (or anything inside it)."""
    body = getattr(ent, 'body', None)
    ctx = body.assemblyContext if body is not None else getattr(ent, 'assemblyContext', None)
    if ctx is None:
        return False
    path, want = ctx.fullPathName, part.fullPathName
    return path == want or path.startswith(want + '+')


def _default_edge(face):
    """The face's longest straight edge, for when no X edge is picked."""
    best, length = None, 0.0
    for edge in face.edges:
        if isinstance(edge.geometry, adsk.core.Line3D) and edge.length > length:
            best, length = edge, edge.length
    if best is None:
        raise FixtureError('The face has no straight edge to take X from. Pick an X edge.')
    return best


def plan(design, face, edge=None, mode=om.SITS_DOWN, turns=0, flip=False):
    """{'frame': (x, y, z), 'center': bottom center (world), 'size': (sx, sy, sz)} for the part as
    it is now."""
    _, _, part = find_part(design)
    if not on_part(face, part):
        raise FixtureError('Pick a face on the part ({}).'.format(part.name))
    if edge is not None and not on_part(edge, part) and adsk.fusion.BRepEdge.cast(edge):
        raise FixtureError('Pick an X edge on the part, or a sketch line / construction axis.')
    ok, normal = face.evaluator.getNormalAtPoint(face.pointOnFace)
    if not isinstance(face.geometry, adsk.core.Plane):
        raise FixtureError('Pick a flat face.')
    try:
        frame = om.axes(_vec(normal), rig_ops.direction(edge or _default_edge(face)), mode, turns, flip)
    except rm.RigError as ex:
        raise FixtureError(str(ex))
    bodies = stock_ops._part_bodies(part)
    if not bodies:
        raise FixtureError('The part has no visible solid bodies.')
    corners = stock_ops.box_corners(bodies, adsk.core.Vector3D.create(*frame[0]),
                                    adsk.core.Vector3D.create(*frame[1]))
    lo, hi = om.extents(corners, frame)
    return {'frame': frame, 'center': om.bottom_center(corners, frame),
            'size': tuple(h - l for l, h in zip(lo, hi))}


def _holders(design, part):
    """Joints and as-built joints anywhere in the design that attach the part or anything in it.
    A joint names its occurrences by path from its own component or from the root (Fusion does
    both), so any tail of the part's root path counts."""
    segs = part.fullPathName.split('+')
    tails = ['+'.join(segs[k:]) for k in range(len(segs))]

    def holds(path):
        return any(path == t or path.startswith(t + '+') for t in tails)

    out = []
    for comp in design.allComponents:
        for joint in list(comp.joints) + list(comp.asBuiltJoints):
            for side in ('occurrenceOne', 'occurrenceTwo'):
                try:
                    o = getattr(joint, side)
                    if o is not None and holds(o.fullPathName):
                        out.append(joint)
                        break
                except Exception:
                    pass
    return out


def _matrix(origin, frame):
    m = adsk.core.Matrix3D.create()
    m.setWithCoordinateSystem(adsk.core.Point3D.create(*origin), *(adsk.core.Vector3D.create(*v) for v in frame))
    return m


JOINT_NAME = 'FM Part'


def _world(design):
    _, _, part = find_part(design)
    return part.transform2


def _local(frame_inv, m):
    out = m.copy()
    out.transformBy(frame_inv)
    return out


def _residual(design, frame_inv, want_local):
    """(rotation error, (dx, dy, dz) still to go in FM_Part's frame) for the part as it is now."""
    now = _local(frame_inv, _world(design))
    rot = sum(abs(now.getCell(r, c) - want_local.getCell(r, c)) for r in range(3) for c in range(3))
    return rot, tuple(want_local.getCell(r, 3) - now.getCell(r, 3) for r in range(3))


def _face_joint(design, face, origin, flip):
    geo = adsk.fusion.JointGeometry.createByPlanarFace(face, None, adsk.fusion.JointKeyPointTypes.CenterKeyPoint)
    ji = design.rootComponent.joints.createInput(geo, origin)
    ji.setAsRigidJointMotion()
    ji.isFlipped = flip
    try:
        joint = design.rootComponent.joints.add(ji)
    except Exception as ex:
        raise FixtureError('Could not joint the part to {}: {}'.format(PART_ORIGIN, ex))
    joint.name = JOINT_NAME
    return joint


def _turn(design, joint, frame_inv, want_local):
    """Set the joint's angle so the part is turned as wanted. False when no angle does it (the
    joint is the wrong way up)."""
    best = None
    for quarter in range(4):
        joint.angle.value = quarter * math.pi / 2
        rot, _ = _residual(design, frame_inv, want_local)
        if best is None or rot < best[0]:
            best = (rot, joint.angle.value)
    joint.angle.value = best[1]
    if best[0] < 1e-4:
        return True
    # An X edge that isn't square to the face's own axes: solve the remaining angle.
    now = _local(frame_inv, _world(design))
    err = (math.atan2(want_local.getCell(1, 0), want_local.getCell(0, 0))
           - math.atan2(now.getCell(1, 0), now.getCell(0, 0)))
    for a in (best[1] + err, best[1] - err):
        joint.angle.value = a
        if _residual(design, frame_inv, want_local)[0] < 1e-4:
            return True
    return False


def place(design, result, face):
    """Hold the part with a rigid joint from the picked face to FM_Part, set so result['center']
    lands on FM_Part with result['frame'] along its axes. A joint (not a moved, grounded part)
    keeps the part following Model Component when PartLift changes. Returns message lines."""
    model, native, part = find_part(design)
    origin = _part_origin(model)
    frame_inv = origin.transform.copy()
    frame_inv.invert()
    to_frame = _matrix(result['center'], result['frame'])
    to_frame.invert()
    want = part.transform2.copy()                    # world, as the part is now
    want.transformBy(to_frame)                       # into the picked frame (bottom center at 0)
    want.transformBy(origin.transform)               # onto FM_Part
    want_local = _local(frame_inv, want)             # in FM_Part's frame

    msgs = []
    holders = _holders(design, part)
    names = [j.name for j in holders]
    for joint in holders:
        joint.deleteMe()
    if names:
        msgs.append('Removed joints that held the part: {}.'.format(', '.join(names)))
    if native.isGroundToParent:
        native.isGroundToParent = False

    joint = None
    for flip in (False, True):
        joint = _face_joint(design, face, origin, flip)
        if _turn(design, joint, frame_inv, want_local):
            break
        joint.deleteMe()
        joint = None
    if joint is None:
        raise FixtureError('Could not turn the part to the picked orientation with a joint.')

    # Offsets: measure how each one moves the part in FM_Part's frame, then solve.
    _, need = _residual(design, frame_inv, want_local)
    offsets = (joint.offsetX, joint.offsetY, joint.offset)
    cols = []
    for off in offsets:
        off.value = 1.0
        _, moved = _residual(design, frame_inv, want_local)
        off.value = 0.0
        cols.append(tuple(n - m for n, m in zip(need, moved)))   # displacement per cm
    try:
        solved = rm.solve3(cols, need)
    except rm.RigError:
        raise FixtureError('The part could not be jointed in this orientation. Pick another face or edge.')
    for off, v in zip(offsets, solved):
        off.value = v
    rot, left = _residual(design, frame_inv, want_local)
    if rot > 1e-4 or max(abs(v) for v in left) > 1e-4:
        raise FixtureError('The part could not be jointed where it should go (off by {:.3f} mm).'.format(
            10.0 * max(abs(v) for v in left)))
    if joint.healthState != adsk.fusion.FeatureHealthStates.HealthyFeatureHealthState:
        raise FixtureError('The part joint does not solve: {}'.format(joint.errorOrWarningMessage))
    msgs.append('{} jointed to {} ("{}").'.format(part.name, PART_ORIGIN, JOINT_NAME))
    return msgs
