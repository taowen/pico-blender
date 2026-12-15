"""Publish a validated local bundle without modifying the Blender master."""

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import usdz
from verify import verify


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("blend", type=Path)
    ap.add_argument("output", type=Path)
    ap.add_argument("--collection", default="Stage")
    ap.add_argument("--root", default="Root")
    ap.add_argument("--position", nargs=3, type=float, default=[0, 1.24, -1.27])
    ap.add_argument(
        "--ao", type=float, default=0, help="Self occlusion reach in metres"
    )
    args = ap.parse_args()
    dst = args.output.resolve()
    if dst.exists():
        ap.error("Choose a new output directory")
    dst.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=dst.parent) as scratch:
        work = Path(scratch)
        subprocess.run(
            [
                sys.executable,
                "-B",
                str(Path(__file__).with_name("sample.py")),
                str(args.blend.resolve(strict=True)),
                args.collection,
                args.root,
                *map(str, args.position),
            ],
            cwd=work,
            check=True,
        )
        out = work / "assets"
        out.mkdir()
        groups, finishes, maps = {}, {}, {}
        for key, parts in json.loads((work / "geometry.json").read_text()).items():
            groups[key] = {}
            for i, row in enumerate(parts):
                name = f"Mat{i}"
                groups[key][name] = row["mesh"]
                finishes[key, name] = row["finish"]
                if row["texture"]:
                    maps[key, name] = row["texture"]
        if args.ao > 0 and maps:
            import numpy as np
            from bake import Baker
            from PIL import Image

            baker = Baker()
            for (key, name), tex in maps.items():
                file = work / (tex + ".png")
                image = Image.open(file).convert("RGB")
                mask = baker.render(groups[key], name, image.size, reach=args.ao)
                value = np.array(image) * (1 - 0.8 * np.array(mask) / 255.0)[
                    :, :, None
                ] ** (1 / 2.2)
                Image.fromarray(np.rint(value).astype("uint8")).save(file)
        previous = os.getcwd()
        try:
            os.chdir(work)
            count = usdz.export(groups, out, finishes, maps)
        finally:
            os.chdir(previous)
        for file in ("stage.json", "choreo.bin"):
            shutil.copyfile(work / file, out / file)
        result = verify(out)
        if count != result["triangles"]:
            raise ValueError("Triangle count changed")
        out.rename(dst)
        print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
