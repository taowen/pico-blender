"""Build a portal-relative path from a verified USD actor, without the Editor."""

from dataclasses import asdict, dataclass

import numpy as np
from pxr import Gf, Usd

from .files import digest, read
from .geometry import extent, mesh_edges, required_distance
from .skinning import Rig
from .transforms import rigid_poses


@dataclass(frozen=True)
class Interaction:
    """Maximum translation in a sphere around the authored path, in metres."""

    start: int
    release: int
    rejoin: int
    radius: float

    def validate(self, first, last):
        if not first <= self.start < self.release < self.rejoin <= last:
            raise ValueError("Expected first <= start < release < rejoin <= last")
        if not np.isfinite(self.radius) or self.radius <= 0:
            raise ValueError("Interaction radius must be positive and finite")

    def radius_at(self, frame):
        return self.radius if self.start <= frame <= self.rejoin else 0.0


def route(
    folder, gate, radius, depth, steps, fov=(72, 72), fill=0.88, interaction=None
):
    if not 1 <= steps <= 16 or not all(
        np.isfinite(n) and n > 0 for n in (radius, depth)
    ):
        raise ValueError("Use positive dimensions and 1–16 substeps")
    data = read(folder / "performance.json")
    asset = folder / "actor.usdz"
    if digest(asset) != data.get("assetSha256"):
        raise ValueError("Export the actor again: missing or changed SHA-256")
    stage = Usd.Stage.Open(str(asset.resolve()))
    rig = Rig(stage)
    meshes = rig.meshes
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
    if interaction:
        interaction.validate(first, last)
    poses, rotations = [], []
    for position, q in rigid_poses(matrices, gate):
        rotations.append(q)
        poses.append([*position, *q.GetImaginary(), q.GetReal()])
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
        reach = interaction.radius_at(frame) if interaction else 0.0
        front = xform[2, 3] > 0
        if side is not None and side != front:
            crossings.append({"frame": frame, "direction": "out" if front else "in"})
        side = front
        sample = rig.sample(frame)
        lo, hi = np.inf, -np.inf
        for n, mesh in enumerate(meshes):
            points = sample.points(mesh, xform)
            distance = required_distance(points, slopes, reach)
            if distance > framing["distanceM"]:
                framing.update(
                    distanceM=distance, frame=frame, mesh=str(mesh.GetPath())
                )
            a, b, r = extent(points, edges[n], previous[n], depth)
            lo, hi = min(lo, a), max(hi, b)
            previous[n] = points
            if r > peak["radiusM"]:
                peak = {"radiusM": r, "frame": frame, "mesh": str(mesh.GetPath())}
        if reach and lo <= depth + reach:
            raise ValueError(
                f"Frame {frame}: interaction offset {reach:.4f} m exceeds room clearance {lo - depth:.4f} m"
            )
        state = "room" if lo > depth else "inside" if hi < -depth else "straddling"
        if not states or states[-1]["state"] != state:
            states.append({"state": state, "frame": frame})
    result = {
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

    if interaction:
        result["interaction"] = asdict(interaction)
    return result
