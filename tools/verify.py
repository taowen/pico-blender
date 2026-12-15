"""Check the actual package contents, motion data and optional APK copies."""

import argparse
import io
import json
import re
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from PIL import Image
from pxr import Usd, UsdGeom, UsdShade
from texture import read_map


def check(ok, message):
    if not ok:
        raise ValueError(message)


def meshes(path):
    stage = Usd.Stage.Open(str(path))
    check(stage and stage.GetDefaultPrim(), "Missing default prim")
    check(
        UsdGeom.GetStageUpAxis(stage) == "Y"
        and UsdGeom.GetStageMetersPerUnit(stage) == 1,
        "Expected metres and Y up",
    )
    for prim in stage.Traverse():
        if not prim.IsA(UsdGeom.Mesh):
            continue
        mesh = UsdGeom.Mesh(prim)
        p = np.array(mesh.GetPointsAttr().Get())
        n = np.array(mesh.GetNormalsAttr().Get())
        f = np.array(mesh.GetFaceVertexIndicesAttr().Get(), np.int32)
        check(
            len(f) > 0
            and np.all(np.asarray(mesh.GetFaceVertexCountsAttr().Get()) == 3)
            and f.size % 3 == 0,
            "Expected triangles",
        )
        check(
            f.min() >= 0 and f.max() < len(p) and np.isfinite(p).all(),
            "Invalid positions or indices",
        )
        check(
            n.shape == p.shape
            and np.allclose(np.linalg.norm(n, axis=1), 1, atol=0.002),
            "Invalid normals",
        )
        mat = UsdShade.MaterialBindingAPI(prim).ComputeBoundMaterial()[0]
        sh = UsdShade.Shader(mat.GetSurfaceOutput().GetConnectedSource()[0].GetPrim())
        color = tuple(sh.GetInput("diffuseColor").Get())
        texture = read_map(mesh, sh, path)
        uv = np.zeros((len(p), 2))
        img = None
        if texture:
            uv, _, raw = texture
            check(np.allclose(color, 1.0), "Map would be tinted twice")
            img = Image.open(io.BytesIO(raw)).convert("RGB")
        yield (
            p,
            n,
            f,
            uv,
            img,
            color,
            tuple(sh.GetInput("emissiveColor").Get()),
            sh.GetInput("roughness").Get(),
            sh.GetInput("metallic").Get() if sh.GetInput("metallic") else 0.0,
        )


def score(folder):
    stage = json.loads((folder / "stage.json").read_text())
    names = stage["parts"]
    check(
        all(re.fullmatch("[a-zA-Z_][a-zA-Z_0-9]*", k) for k in [stage["root"], *names]),
        "Invalid asset name",
    )
    check(
        len(names) > 0
        and len(stage["parents"]) == len(names)
        and all(-1 <= x < i for i, x in enumerate(stage["parents"])),
        "Invalid hierarchy",
    )
    check(1 <= stage["hz"] <= 240 and 1 <= stage["seconds"] <= 600, "Invalid duration")
    count = stage["hz"] * stage["seconds"] + 1
    motion = folder / "choreo.bin"
    check(motion.stat().st_size == count * len(names) * 24, "Wrong motion size")
    rows = np.fromfile(motion, "<f4").reshape(count, len(names), 6)
    check(np.isfinite(rows).all(), "Nonfinite transforms")
    return stage, rows


def verify(folder, apk=None):
    stage, rows = score(folder)
    packages = sorted({stage["root"], *stage["parts"]})
    triangles = maps = 0
    files = ["stage.json", "choreo.bin"]
    for name in packages:
        files.append(name + ".usdz")
        parts = list(meshes(folder / files[-1]))
        check(parts, "No geometry")
        for part in parts:
            triangles += part[2].size // 3
            maps += int(part[4] is not None)
    if apk:
        with ZipFile(apk) as z:
            for file in files:
                check(
                    z.read("assets/" + file) == (folder / file).read_bytes(),
                    "APK mismatch " + file,
                )
    return {
        "samples": len(rows),
        "packages": len(packages),
        "triangles": triangles,
        "maps": maps,
        "bytes": sum((folder / f).stat().st_size for f in files),
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("folder", type=Path)
    parser.add_argument("--apk", type=Path)
    args = parser.parse_args()
    print(json.dumps(verify(args.folder, args.apk), indent=2))
