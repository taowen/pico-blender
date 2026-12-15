"""Compose the same animated USDZ on an authored or captured world track."""

import argparse
import csv
import json
import os
from pathlib import Path

import numpy as np
from pxr import Gf, Usd, UsdGeom


def read_track(path, first, last):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    if [int(r["frame"]) for r in rows] != list(range(first, last + 1)):
        raise ValueError("Expected one ordered sample for every frame")
    for row in rows:
        values = np.array(
            [float(row[k]) for k in ("x", "y", "z", "qx", "qy", "qz", "qw")]
        )
        if not np.isfinite(values).all() or abs(np.linalg.norm(values[3:]) - 1) > 1e-4:
            raise ValueError(f"Invalid pose at {row['frame']}")
        quat = Gf.Quatd(values[6], Gf.Vec3d(*values[3:6])).GetNormalized()
        mat = Gf.Matrix4d(1).SetRotate(quat).SetTranslateOnly(Gf.Vec3d(*values[:3]))
        yield np.array(mat).T


def compose(asset, output, frames, fps, matrices):
    if output.exists():
        raise FileExistsError(output)
    if output.suffix != ".usda":
        raise ValueError("Choose a new .usda file")
    first, last = frames
    stage = Usd.Stage.CreateInMemory()
    UsdGeom.SetStageUpAxis(stage, UsdGeom.Tokens.y)
    UsdGeom.SetStageMetersPerUnit(stage, 1.0)
    stage.SetTimeCodesPerSecond(fps)
    stage.SetFramesPerSecond(fps)
    stage.SetStartTimeCode(first)
    stage.SetEndTimeCode(last)
    motion = UsdGeom.Xform.Define(stage, "/Performance")
    stage.SetDefaultPrim(motion.GetPrim())
    translate = motion.AddTranslateOp()
    orient = motion.AddOrientOp(UsdGeom.XformOp.PrecisionDouble)
    previous = None
    for frame, matrix in zip(range(first, last + 1), matrices, strict=True):
        m = Gf.Matrix4d(np.array(matrix, dtype=float).T.tolist())
        q = m.ExtractRotationQuat().GetNormalized()
        if previous is not None and Gf.Dot(previous, q) < 0:
            q = -q
        translate.Set(m.ExtractTranslation(), frame)
        orient.Set(q, frame)
        previous = q
    # Author the reference on the layer, so its relative path resolves
    # against the destination directory, never the process working directory.
    from pxr import Sdf

    layer = Sdf.Layer.CreateAnonymous("rehearsal.usda")
    layer.TransferContent(stage.GetRootLayer())
    spec = Sdf.CreatePrimInLayer(layer, "/Performance/Actor")
    spec.specifier = Sdf.SpecifierDef
    relative = Path(
        os.path.relpath(asset.resolve(strict=True), output.parent)
    ).as_posix()
    spec.referenceList.prependedItems = [Sdf.Reference(relative)]
    with output.open("x", encoding="utf8", newline="\n") as file:
        file.write(layer.ExportToString())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--track", type=Path)
    args = parser.parse_args()
    data = json.loads((args.folder / "performance.json").read_text(encoding="utf8"))
    track = (
        read_track(args.track, *data["frames"])
        if args.track
        else data["rootWorldYUpMeters"]
    )
    compose(args.folder / "actor.usdz", args.output, data["frames"], data["fps"], track)
