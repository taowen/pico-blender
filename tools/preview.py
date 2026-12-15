"""Read the USDZ files back through a desktop approximation of PBR lighting."""

import argparse
import subprocess
from pathlib import Path

import cameras
import numpy as np
from motion import transforms
from PIL import Image
from shader import ctx, fb, prog
from verify import meshes, score

parser = argparse.ArgumentParser()
parser.add_argument("folder", type=Path)
parser.add_argument("output", type=Path)
parser.add_argument("--still", type=float, default=0)
parser.add_argument("--view", choices=cameras.views, default="near")
parser.add_argument("--fov", type=float, default=36)
parser.add_argument("--clip", nargs=2, type=float, metavar=("START", "END"))
args = parser.parse_args()
stage, seq = score(args.folder)
base = stage["root"]
parts, parents, hz = stage["parts"], stage["parents"], stage["hz"]
if not 0 <= args.still <= stage["seconds"] or not 5 < args.fov < 150:
    parser.error("Invalid time or FOV")
assets = {}
for name in set(parts + [base]):
    assets[name] = []
    for p, n, idx, uv, img, color, glow, rough, metal in meshes(
        args.folder / (name + ".usdz")
    ):
        tex = None
        if img is not None:
            img = img.transpose(Image.Transpose.FLIP_TOP_BOTTOM)
            tex = ctx.texture(img.size, 3, img.tobytes())
            tex.repeat_y = False
            tex.build_mipmaps()
        v = ctx.buffer(np.hstack([p, n, uv]).astype("f4"))
        ix = ctx.buffer(idx)
        va = ctx.vertex_array(prog, [(v, "3f 3f 2f", "p", "n", "st")], ix)
        assets[name].append((va, color, glow, rough, tex, metal))


def draw(name, mat):
    prog["model"].write(mat.T.astype("f4").tobytes())
    for va, color, glow, rough, tex, metal in assets[name]:
        prog["mapped"].value = tex is not None
        if tex:
            tex.use(0)
        prog["metal"].value = metal
        prog["roughness"].value = rough
        prog["base"].value = color
        prog["glow"].value = glow
        va.render()


eye, proj = cameras.camera(cameras.views[args.view], args.fov, origin=stage["position"])
prog["camera"].write(proj.T.astype("f4").tobytes())
prog["eye"].value = tuple(eye)


def render(i):
    fb.clear(0.045, 0.08, 0.115, 1)
    draw(base, np.eye(4))
    for name, mat in zip(parts, transforms(seq[i], parents)):
        draw(name, mat)
    return fb.read()


if args.clip:
    first, last = [round(t * hz) for t in args.clip]
    if not 0 <= first < last < len(seq):
        parser.error("Invalid clip range")
    cmd = [
        "ffmpeg",
        "-v",
        "error",
        "-n",
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "1920x1080",
        "-r",
        str(hz),
        "-i",
        "pipe:0",
        "-vf",
        "vflip",
        "-c:v",
        "libx264",
        "-pix_fmt",
        "yuv420p",
        str(args.output),
    ]
    with subprocess.Popen(cmd, stdin=subprocess.PIPE) as enc:
        for i in range(first, last):
            enc.stdin.write(render(i))
        enc.stdin.close()
        if enc.wait():
            raise RuntimeError("FFmpeg failed")
else:
    i = round(args.still * hz)
    Image.frombytes("RGB", fb.size, render(i)).transpose(
        Image.Transpose.FLIP_TOP_BOTTOM
    ).save(args.output)
print(ctx.info["GL_RENDERER"])
