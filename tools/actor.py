"""Export a reusable in-place character and verify every vertex with OpenUSD."""

import argparse
import hashlib
import json
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np
from markers import timeline
from pxr import Ar, Usd, UsdGeom, UsdShade, UsdSkel, UsdUtils
from skinning import Rig


def verify(folder, source, tolerance, review=False):
    path = folder / "actor.usdz"
    stage = Usd.Stage.Open(str(path))
    if (
        not stage
        or not stage.GetDefaultPrim()
        or UsdGeom.GetStageUpAxis(stage) != "Y"
        or UsdGeom.GetStageMetersPerUnit(stage) != 1
    ):
        raise ValueError("Expected Y-up USDZ in metres with default prim")
    if [stage.GetStartTimeCode(), stage.GetEndTimeCode()] != source[
        "frames"
    ] or stage.GetTimeCodesPerSecond() != source["fps"]:
        raise ValueError("Timeline mismatch")
    _, assets, missing = UsdUtils.ComputeAllDependencies(str(path))
    if missing or any(
        Path(Ar.SplitPackageRelativePathOuter(asset)[0]) != path.resolve()
        for asset in assets
    ):
        raise ValueError(f"Unresolved or external assets: {missing}, {assets}")
    # Root motion belongs to the sidecar, never to the in-place rig.
    skel_roots = [p for p in stage.Traverse() if p.IsA(UsdSkel.Root)]
    if len(skel_roots) != 1:
        raise ValueError("Expected a single in-place skeletal root")
    local = UsdGeom.Xformable(skel_roots[0])
    for frame in range(source["frames"][0], source["frames"][1] + 1):
        if not np.allclose(
            np.array(local.GetLocalTransformation(frame)), np.eye(4), atol=1e-5
        ):
            raise ValueError(f"Residual object motion at frame {frame}")
    rig = Rig(stage)
    prims, query, targets = rig.prims, rig.query, rig.targets
    if len(targets) != source["skins"]:
        raise ValueError("Skin binding count changed")
    if len(query.GetJointOrder()) > 512:
        raise ValueError("More than 512 joints in the exported Spatial Editor skeleton")
    peak_influences = 0
    for path_key, target in targets.items():
        _, weights = target.ComputeJointInfluences()
        values = np.asarray(weights).reshape(-1, target.GetNumInfluencesPerComponent())
        if (
            not np.isfinite(values).all()
            or (values < 0).any()
            or not np.allclose(values.sum(axis=1), 1, atol=1e-5)
        ):
            raise ValueError(f"{path_key}: invalid joint weights")
        peak_influences = max(peak_influences, int((values > 0).sum(axis=1).max()))
        if peak_influences > 4:
            raise ValueError(f"{path_key}: more than four influences after export")
    shapes = sum(p.IsA(UsdSkel.BlendShape) for p in prims)
    if shapes != source["shapes"]:
        raise ValueError("Shape key count changed")
    meshes = {}
    for p in prims:
        if not str(p.GetPath()).isascii():
            raise ValueError(f"Non-ASCII USD path: {p.GetPath()}")
        if not p.IsA(UsdGeom.Mesh):
            continue
        name = p.GetParent().GetAttribute("userProperties:blender:object_name").Get()
        if not name or name in meshes:
            raise ValueError(f"Missing or duplicate Blender name for {p.GetPath()}")
        meshes[name] = UsdGeom.Mesh(p)
    if set(meshes) != set(source["meshes"]):
        raise ValueError(f"Mesh mismatch: {set(meshes) ^ set(source['meshes'])}")
    peak = {"error_m": -1.0}
    if review:
        errors = {
            name: np.zeros(count, dtype=np.float32)
            for name, count in source["meshes"].items()
        }
    with (folder / "world.f32").open("rb") as stream:
        for offset in range(len(source["roots"])):
            frame = source["frames"][0] + offset
            sample = rig.sample(frame)
            for name, count in source["meshes"].items():
                actual = sample.points(
                    meshes[name], np.asarray(source["roots"][offset])
                )
                if len(actual) != count:
                    raise ValueError(f"Topology mismatch: {name} at {frame}")
                expected = np.fromfile(stream, "<f4", count * 3).reshape(count, 3)
                delta = np.linalg.norm(expected - actual, axis=1)
                if not np.isfinite(delta).all() or delta.max() > tolerance:
                    raise ValueError(
                        f"{name} frame {frame}, vertex {delta.argmax()}: {delta.max()} m"
                    )
                if review:
                    np.maximum(errors[name], delta, out=errors[name])
                if delta.max() > peak["error_m"]:
                    peak = {
                        "error_m": float(delta.max()),
                        "mesh": name,
                        "vertex": int(delta.argmax()),
                        "frame": frame,
                    }
    if review:
        with (folder / "errors.f32").open("wb") as stream:
            for values in errors.values():
                values.tofile(stream)
    return {
        "peak": peak,
        "maxInfluences": peak_influences,
        "weightChanges": source["weightChanges"],
        "joints": len(query.GetJointOrder()),
        "shapes": shapes,
        "materials": sum(p.IsA(UsdShade.Material) for p in prims),
        "meshes": len(meshes),
        "skinned": len(targets),
        "vertices": sum(source["meshes"].values()),
        "skeleton": str(query.GetPrim().GetPath()),
        "animation": str(query.GetAnimQuery().GetPrim().GetPath()),
        "textures": len(assets),
    }


def export(
    blend, rig, output, tolerance=0.001, cache_mib=512, clip=None, review_blend=False
):
    if not np.isfinite(tolerance) or tolerance <= 0 or cache_mib < 1:
        raise ValueError("Expected positive tolerance and cache size")
    dst = output.resolve()
    if dst.exists():
        raise FileExistsError(dst)
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent) as temp:
        work = Path(temp)
        subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(__file__).with_name("actor_sample.py")),
                str(blend.resolve(strict=True)),
                rig,
                str(work),
                str(cache_mib * 1024**2),
                clip or "",
            ],
            cwd=work,
            check=True,
        )
        data = json.loads((work / "source.json").read_text(encoding="utf8"))
        clips, cues = timeline(data)
        stats = verify(work, data, tolerance, review_blend)
        with (work / "actor.usdz").open("rb") as stream:
            sha = hashlib.file_digest(stream, "sha256").hexdigest()
        manifest = {
            "assetSha256": sha,
            "version": 1,
            "asset": "actor.usdz",
            "frames": data["frames"],
            "fps": data["fps"],
            "clips": clips,
            "cues": cues,
            "rootWorldYUpMeters": data["roots"],
            "verification": stats,
        }
        ready = work / "ready"
        ready.mkdir()
        (work / "actor.usdz").rename(ready / "actor.usdz")
        if review_blend:
            subprocess.run(
                [
                    sys.executable,
                    "-B",
                    str(Path(__file__).with_name("review.py")),
                    str(blend.resolve(strict=True)),
                    str(work),
                    str(stats["peak"]["frame"]),
                    stats["peak"]["mesh"],
                ],
                cwd=work,
                check=True,
            )
            (work / "review.blend").rename(ready / "review.blend")
        (ready / "performance.json").write_text(
            json.dumps(manifest, allow_nan=False), encoding="utf8"
        )
        ready.rename(dst)
        return manifest


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("blend", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--rig", required=True)
    parser.add_argument(
        "--review-blend",
        action="store_true",
        help="Save editable trimmed weights and a per-vertex error attribute",
    )
    parser.add_argument("--clip", help="Only deliver the named clip and its cues")
    parser.add_argument("--tolerance", type=float, default=0.001)
    parser.add_argument("--cache-mib", type=int, default=512)
    print(json.dumps(export(**vars(parser.parse_args()))["verification"], indent=2))
