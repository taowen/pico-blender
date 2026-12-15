"""Audit a Blender rehearsal independently of the rigid USDZ exporter."""
import argparse
import json
from pathlib import Path

import numpy as np


def transfer(a, b):
    """Compare two evaluated poses at the *same* frame, in metres."""
    ma, va = a
    mb, vb = b
    if va.shape != vb.shape or not len(va):
        raise ValueError("Handoff requires matching, nonempty vertex arrays")
    relative = ma[:3, :3].T @ mb[:3, :3]
    sine = np.linalg.norm(relative - relative.T) / np.sqrt(8)
    cosine = (np.trace(relative) - 1) / 2
    return dict(origin_m=float(np.linalg.norm(ma[:3, 3] - mb[:3, 3])),
                angle_deg=float(np.degrees(np.arctan2(sine, cosine))),
                skin_m=float(np.linalg.norm(va - vb, axis=1).max()))


def clearance(local, radius, depth):
    """Conservative radial margin for vertices in a circular gate's slab."""
    near = local[np.abs(local[:, 1]) <= depth]
    if not len(near):
        return None
    return float(radius - np.hypot(near[:, 0], near[:, 2]).max())


def audit(scene, gate, actors, cuts, radius, depth, tolerance, degrees):
    import bpy

    if len(actors) != len(cuts) + 1 or cuts != sorted(set(cuts)):
        raise ValueError("Supply one more mesh than ordered, distinct cuts")
    if any(not scene.frame_start < c < scene.frame_end for c in cuts):
        raise ValueError("Cut outside rehearsal")
    if not all(np.isfinite(x) and x > 0 for x in (radius, depth, tolerance, degrees)):
        raise ValueError("Expected positive finite dimensions and tolerances")
    unit = scene.unit_settings.scale_length
    report = dict(handoffs=[], crossings=[], minimum_margin_m=None, errors=[])
    last_y = None
    for frame in range(scene.frame_start, scene.frame_end + 1):
        scene.frame_set(frame)
        deps = bpy.context.evaluated_depsgraph_get()

        def rigid(obj):
            mat = np.array(obj.evaluated_get(deps).matrix_world)
            r = mat[:3, :3]
            if np.linalg.det(r) < 0 or not np.allclose(r.T @ r, np.eye(3), atol=1e-5):
                raise ValueError(f"{obj.name}: apply scale and shear")
            mat[:3, 3] *= unit
            return mat

        def pose(obj):
            mat = rigid(obj)
            mesh = obj.evaluated_get(deps).data
            vertices = np.empty(3 * len(mesh.vertices), np.float32)
            mesh.vertices.foreach_get("co", vertices)
            world = vertices.reshape(-1, 3) * unit @ mat[:3, :3].T + mat[:3, 3]
            if not len(world) or not np.isfinite(world).all():
                raise ValueError(f"{obj.name}: invalid geometry")
            return mat, world

        i = sum(frame >= c for c in cuts)
        if [a for a in actors if not a.hide_render] != [actors[i]]:
            report["errors"].append(f"{frame}: wrong render visibility")
        if frame in cuts:
            # A disabled outgoing mesh may still hold the previous frame.
            actors[i - 1].hide_viewport = False
            bpy.context.view_layer.update()
        current = pose(actors[i])
        if frame in cuts:
            result = transfer(pose(actors[i - 1]), current)
            report["handoffs"].append(dict(frame=frame, **result))
            if max(result["origin_m"], result["skin_m"]) > tolerance or result["angle_deg"] > degrees:
                report["errors"].append(f"{frame}: discontinuous handoff")
        g = rigid(gate)
        local = (current[1] - g[:3, 3]) @ g[:3, :3]
        y = ((current[0][:3, 3] - g[:3, 3]) @ g[:3, :3])[1]
        if last_y is not None and (last_y < 0) != (y < 0):
            report["crossings"].append(dict(frame=frame, direction="out" if y < 0 else "in"))
        last_y = y
        margin = clearance(local, radius, depth)
        if margin is not None:
            old = report["minimum_margin_m"]
            if old is None or old > margin:
                report.update(minimum_margin_m=margin, closest_frame=frame)
            if margin < 0:
                report["errors"].append(f"{frame}: outside aperture")
    return report


if __name__ == "__main__":
    import bpy

    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("blend", type=Path)
    p.add_argument("--gate", required=True)
    p.add_argument("--actors", nargs="+", required=True)
    p.add_argument("--cuts", type=int, nargs="*", default=[])
    p.add_argument("--radius", type=float, required=True)
    p.add_argument("--depth", type=float, default=0.03)
    p.add_argument("--tolerance", type=float, default=0.002)
    p.add_argument("--degrees", type=float, default=1.0)
    p.add_argument("--expect", nargs="+", choices=("out", "in"))
    p.add_argument("--report", type=Path)
    args = p.parse_args()
    bpy.ops.wm.open_mainfile(filepath=str(args.blend.resolve()), use_scripts=False)
    scene = bpy.context.scene
    result = audit(scene, scene.objects[args.gate], [scene.objects[n] for n in args.actors],
                   args.cuts, args.radius, args.depth, args.tolerance, args.degrees)
    if args.expect and [c["direction"] for c in result["crossings"]] != args.expect:
        result["errors"].append("Unexpected crossing sequence")
    output = json.dumps(result, indent=2)
    print(output)
    if args.report:
        with args.report.open("x", encoding="utf8") as file:
            file.write(output)
    if result["errors"]:
        raise SystemExit(1)
