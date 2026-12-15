"""Bake a portal-relative route and measure the complete animated USD actor."""

import argparse
import json
from pathlib import Path

import numpy as np
from actor import deform
from editor import audit, digest, read
from pxr import Gf, Usd, UsdGeom, UsdSkel


def gate_matrix(center, outward, up):
    """Map Y-up world positions into a window whose +Z faces the viewer."""

    def unit(v):
        length = np.linalg.norm(v)
        if not np.isfinite(length) or length < 1e-8:
            raise ValueError("Invalid gate normal or parallel up vector")
        return np.asarray(v) / length

    z = unit(outward)
    x = unit(np.cross(up, z))
    result = np.eye(4)
    result[:3, :3] = np.stack([x, np.cross(z, x), z])
    result[:3, 3] = -result[:3, :3] @ center
    if not np.isfinite(result).all():
        raise ValueError("Invalid gate center")
    return result


def segments(a, b, half_depth):
    """Farthest radius where an edge cuts either face of the window slab."""
    peak = 0.0
    for plane in (-half_depth, half_depth):
        cut = (a[:, 2] < plane) != (b[:, 2] < plane)
        if cut.any():
            p, q = a[cut], b[cut]
            t = (plane - p[:, 2]) / (q[:, 2] - p[:, 2])
            xy = p[:, :2] + t[:, None] * (q[:, :2] - p[:, :2])
            peak = max(peak, float(np.linalg.norm(xy, axis=1).max()))
    return peak


def extent(points, edges, previous, half_depth):
    if not len(points) or not np.isfinite(points).all():
        raise ValueError("Missing or invalid mesh vertices")
    low, high = points[:, 2].min(), points[:, 2].max()
    peak = 0.0
    if low <= half_depth and high >= -half_depth:
        near = points[np.abs(points[:, 2]) <= half_depth]
        if len(near):
            peak = float(np.linalg.norm(near[:, :2], axis=1).max())
        peak = max(peak, segments(points[edges[0]], points[edges[1]], half_depth))
    if previous is not None:
        if previous.shape != points.shape:
            raise ValueError("Changing topology")
        peak = max(peak, segments(previous, points, half_depth))
    return low, high, peak


def mesh_edges(mesh):
    indices = np.array(mesh.GetFaceVertexIndicesAttr().Get())
    sizes = np.array(mesh.GetFaceVertexCountsAttr().Get())
    end = np.cumsum(sizes) - 1
    nxt = np.roll(indices, -1)
    nxt[end] = indices[end + 1 - sizes]
    return indices, nxt


def required_distance(points, slopes):
    """Centered pinhole camera. +Z points toward the eye."""
    half_extent = np.abs(points[:, :2]) / slopes
    return float(np.max(points[:, 2] + np.max(half_extent, axis=1)))


def verify_reference(project, source, expected):
    scene = (project / source).resolve(strict=True)
    if not scene.is_relative_to(project.resolve()):
        raise ValueError("Scene outside the Editor project")
    stage = Usd.Stage.Open(str(scene))
    actor = stage.GetPrimAtPath("/Root/Actor")
    if not actor:
        raise ValueError("Missing /Root/Actor")
    refs = {
        Path(spec.layer.realPath)
        for spec in actor.GetPrimStack()
        if spec.layer.realPath.lower().endswith(".usdz")
    }
    if len(refs) != 1 or digest(refs.pop()) != expected:
        raise ValueError("The staged actor does not match the route's USDZ")
    # Blender exports a basis change on the referenced default prim.
    # Reject only the scene's extra transforms, not that basis change.
    if any(
        attr.GetName().startswith("xformOp")
        and any(spec.layer == stage.GetRootLayer() for spec in attr.GetPropertyStack())
        for prim in (actor, actor.GetParent())
        for attr in prim.GetAttributes()
    ):
        raise ValueError("Use the in-place, untransformed editor.py scene")


def route(folder, gate, radius, depth, steps, fov=(72, 72), fill=0.88):
    if not 1 <= steps <= 16 or not all(
        np.isfinite(n) and n > 0 for n in (radius, depth)
    ):
        raise ValueError("Use positive dimensions and 1–16 substeps")
    data = read(folder / "performance.json")
    asset = folder / "actor.usdz"
    if digest(asset) != data.get("assetSha256"):
        raise ValueError("Export the actor again: missing or changed SHA-256")
    stage = Usd.Stage.Open(str(asset.resolve()))
    (root,) = [UsdSkel.Root(p) for p in stage.Traverse() if p.IsA(UsdSkel.Root)]
    cache = UsdSkel.Cache()
    cache.Populate(root, Usd.PrimDefaultPredicate)
    (binding,) = cache.ComputeSkelBindings(root, Usd.PrimDefaultPredicate)
    query = cache.GetSkelQuery(binding.GetSkeleton())
    targets = {t.GetPrim().GetPath(): t for t in binding.GetSkinningTargets()}
    meshes = [UsdGeom.Mesh(p) for p in stage.Traverse() if p.IsA(UsdGeom.Mesh)]
    edges = [mesh_edges(m) for m in meshes]
    first, last = data["frames"]
    fps = data["fps"]
    matrices = data["rootWorldYUpMeters"]
    if (first, last, fps) != (
        stage.GetStartTimeCode(),
        stage.GetEndTimeCode(),
        stage.GetTimeCodesPerSecond(),
    ) or len(matrices) != last - first + 1:
        raise ValueError("Mismatched animation extent")
    if not 0 < fill <= 1 or not all(0 < angle < 180 for angle in fov):
        raise ValueError("Use degrees in (0,180) and fill in (0,1]")
    slopes = np.tan(np.radians(fov) / 2) * fill
    framing = {
        "distanceM": float(radius / min(slopes)),
        "mesh": "aperture",
        "fovDegrees": list(fov),
        "fill": fill,
    }
    poses, rotations = [], []
    for matrix in matrices:
        local = gate @ matrix
        r = local[:3, :3]
        if (
            not np.isfinite(local).all()
            or np.linalg.det(r) < 0
            or not np.allclose(r.T @ r, np.eye(3), atol=1e-5)
        ):
            raise ValueError("Expected rigid actor transforms")
        q = Gf.Matrix4d(local.T.tolist()).ExtractRotationQuat().GetNormalized()
        if rotations and Gf.Dot(rotations[-1], q) < 0:
            q = -q
        rotations.append(q)
        poses.append([*local[:3, 3], *q.GetImaginary(), q.GetReal()])
    previous = [None] * len(meshes)
    peak = {"radiusM": 0.0}
    states, crossings = [], []
    side = None
    for k in range((last - first) * steps + 1):
        i, sub = divmod(k, steps)
        j, t = min(i + 1, last - first), sub / steps
        frame = first + i + t
        xform = np.array(
            Gf.Matrix4d(1).SetRotate(Gf.Slerp(t, rotations[i], rotations[j]))
        ).T
        xform[:3, 3] = (1 - t) * np.array(poses[i][:3]) + t * np.array(poses[j][:3])
        front = xform[2, 3] > 0
        if side is not None and side != front:
            crossings.append({"frame": frame, "direction": "out" if front else "in"})
        side = front
        xf = UsdGeom.XformCache(frame)
        lo, hi = np.inf, -np.inf
        for n, mesh in enumerate(meshes):
            prim = mesh.GetPrim()
            target = targets.get(prim.GetPath())
            pts = mesh.GetPointsAttr().Get(frame)
            if target:
                deform(target, query, frame, pts)
                prim = query.GetPrim()
            world = xform @ np.array(xf.GetLocalToWorldTransform(prim)).T
            points = np.asarray(pts) @ world[:3, :3].T + world[:3, 3]
            distance = required_distance(points, slopes)
            if distance > framing["distanceM"]:
                framing.update(
                    distanceM=distance, frame=frame, mesh=str(mesh.GetPath())
                )
            a, b, r = extent(points, edges[n], previous[n], depth)
            lo, hi = min(lo, a), max(hi, b)
            previous[n] = points
            if r > peak["radiusM"]:
                peak = {"radiusM": r, "frame": frame, "mesh": str(mesh.GetPath())}
        state = "room" if lo > depth else "inside" if hi < -depth else "straddling"
        if not states or states[-1]["state"] != state:
            states.append({"state": state, "frame": frame})
    return {
        "version": 1,
        "fps": fps,
        "firstFrame": first,
        "radiusM": radius,
        "halfDepthM": depth,
        "actorSha256": data["assetSha256"],
        "poses": poses,
        "cues": data["cues"],
        "clips": data["clips"],
        "check": {
            "crossings": crossings,
            "states": states,
            "framing": framing,
            "peak": peak,
            "steps": steps,
            "marginM": radius - peak["radiusM"] if peak["radiusM"] else None,
        },
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("folder", type=Path)
    p.add_argument("bundle", type=Path)
    p.add_argument("source")
    p.add_argument("output", type=Path)
    p.add_argument("--project", type=Path, required=True)
    p.add_argument("--fov", type=float, nargs=2, default=[72.0, 72.0])
    p.add_argument("--fill", type=float, default=0.88)
    p.add_argument("--track", action="append", default=[], metavar="ENTITY=INDEX")
    p.add_argument("--center", type=float, nargs=3, required=True)
    p.add_argument("--outward", type=float, nargs=3, default=[0, 0, 1])
    p.add_argument("--up", type=float, nargs=3, default=[0, 1, 0])
    p.add_argument("--radius", type=float, required=True)
    p.add_argument("--half-depth", type=float, default=0.03)
    p.add_argument("--steps", type=int, default=2)
    p.add_argument("--expect", choices=["out", "in"], nargs="+")
    a = p.parse_args()
    receipt = audit(a.bundle, a.source)
    data = route(
        a.folder,
        gate_matrix(a.center, a.outward, a.up),
        a.radius,
        a.half_depth,
        a.steps,
        a.fov,
        a.fill,
    )
    verify_reference(a.project, a.source, data["actorSha256"])
    if a.track:
        tracks = {}
        for arg in a.track:
            name, separator, index = arg.rpartition("=")
            if not separator or not name or name in tracks or not index.isdecimal():
                p.error("Use one ENTITY=INDEX per unique skinned entity")
            tracks[name] = int(index)
        data["tracks"] = tracks
    data.update({k: receipt[k] for k in ("assetUri", "runtimeSceneKey", "sha256")})
    check = data["check"]
    print(json.dumps(check, indent=2))
    if a.expect:
        planned = ["inside" if a.expect[0] == "out" else "room"]
        for action in a.expect:
            planned.extend(["straddling", "room" if action == "out" else "inside"])
        if [row["state"] for row in check["states"]] != planned:
            raise SystemExit(
                "Full actor did not complete the requested traversal. Check attachments and sampling rate."
            )
    if (check["marginM"] or 0) < 0 or (
        a.expect and a.expect != [c["direction"] for c in check["crossings"]]
    ):
        raise SystemExit("Failed aperture or crossing check")
    with a.output.open("x", encoding="utf8") as f:
        json.dump(data, f, allow_nan=False)
