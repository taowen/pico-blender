"""Render the Blender master through the same perspective as preview.py."""

import argparse
from math import radians, tan
from pathlib import Path

import bpy as b
import cameras
import numpy as np
from mathutils import Matrix

ap = argparse.ArgumentParser()
ap.add_argument("--view", choices=cameras.views, default="near")
ap.add_argument("--fov", type=float, default=36)
ap.add_argument("--still", type=float, default=0)
ap.add_argument("--samples", type=int, default=8)
ap.add_argument("blend", type=Path)
ap.add_argument("output", type=Path)
ap.add_argument("--position", nargs=3, type=float, default=[0, 1.24, -1.27])
args = ap.parse_args()
b.ops.wm.open_mainfile(filepath=str(args.blend.resolve()))
s = b.context.scene
s.frame_set(s.frame_start + round(args.still * s.render.fps))
s.render.use_sequencer = False
s.render.engine = "CYCLES"
s.cycles.samples = args.samples
s.cycles.use_denoising = True
s.render.resolution_x, s.render.resolution_y = 1920, 1080
s.render.resolution_percentage = 100
s.render.pixel_aspect_x = s.render.pixel_aspect_y = 1
cam = s.camera
if cam is None:
    raise ValueError("Assign a scene camera first")
cam.animation_data_clear()
cam.parent = None
cam.constraints.clear()
cam.data.animation_data_clear()
cam.data.type = "PERSP"
eye, proj = cameras.camera(cameras.views[args.view], args.fov, origin=args.position)
basis = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]])
cam.location = basis.T @ eye / s.unit_settings.scale_length
rot = np.vstack(
    (proj[:2, :3] / np.linalg.norm(proj[:2, :3], axis=1)[:, None], -proj[3, :3])
)
cam.rotation_euler = Matrix(basis.T @ rot.T).to_euler()
cam.data.sensor_fit = "VERTICAL"
cam.data.lens = cam.data.sensor_height / (2 * tan(radians(args.fov) * 0.5))
cam.data.shift_x = cam.data.shift_y = 0
cam.data.dof.use_dof = False
b.context.view_layer.update()
from bpy_extras.object_utils import world_to_camera_view
from mathutils import Vector

error = []
for obj in s.objects:
    if obj.type != "MESH" or obj.hide_render:
        continue
    for box in obj.bound_box:
        v = obj.matrix_world @ Vector(box)
        a = proj @ np.r_[basis @ v * s.unit_settings.scale_length, 1]
        uv = world_to_camera_view(s, cam, v)
        error.append(
            np.linalg.norm((np.array(uv[:2]) - (a[:2] / a[3] + 1) / 2) * [1920, 1080])
        )
print("Camera error px", max(error), flush=True)
if max(error) >= 0.01:
    raise ValueError("Camera projection mismatch")
s.render.image_settings.file_format = "PNG"
s.render.film_transparent = True
s.render.image_settings.color_mode = "RGBA"
s.render.filepath = str(args.output.resolve())
b.ops.render.render(write_still=True)
