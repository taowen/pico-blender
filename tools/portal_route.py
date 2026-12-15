"""Bake a portal-relative route and measure the complete animated USD actor."""

import argparse
import json
from pathlib import Path

from editor import audit
from pico_blender.files import digest
from pico_blender.geometry import extent as extent  # noqa: PLC0414 - public compatibility export
from pico_blender.geometry import gate_matrix
from pico_blender.geometry import mesh_edges as mesh_edges  # noqa: PLC0414 - public compatibility export
from pico_blender.geometry import required_distance as required_distance  # noqa: PLC0414 - public compatibility export
from pico_blender.geometry import segments as segments  # noqa: PLC0414 - public compatibility export
from pico_blender.routes import Interaction, route
from pxr import Usd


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
    p.add_argument(
        "--interaction", nargs=4, metavar=("START", "RELEASE", "REJOIN", "RADIUS_M")
    )
    a = p.parse_args()
    window = None
    if a.interaction:
        start, release, rejoin, radius = a.interaction
        window = Interaction(int(start), int(release), int(rejoin), float(radius))
    receipt = audit(a.bundle, a.source)
    data = route(
        a.folder,
        gate_matrix(a.center, a.outward, a.up),
        a.radius,
        a.half_depth,
        a.steps,
        a.fov,
        a.fill,
        window,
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
