"""Blender worker for an optional, editable weight review copy."""

import json
import sys
from pathlib import Path

import bpy
import numpy as np
from influences import prepare


def review(source, work, frame, peak_mesh):
    data = json.loads((work / "source.json").read_text(encoding="utf8"))
    bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False)
    scene = bpy.context.scene
    scene.frame_start, scene.frame_end = data["frames"]
    meshes = [scene.objects[name] for name in data["meshes"]]
    scene.frame_set(scene.frame_end)
    if prepare(meshes, scene.objects[data["rig"]]) != data["weightChanges"]:
        raise ValueError("Source weights changed during export")
    with (work / "errors.f32").open("rb") as stream:
        for obj in meshes:
            if obj.data.users > 1:
                obj.data = obj.data.copy()
            count = data["meshes"][obj.name]
            if len(obj.data.vertices) != count:
                raise ValueError(f"{obj.name}: topology changed during export")
            if "pico_error_mm" in obj.data.attributes:
                raise ValueError(
                    f"{obj.name}: reserved review attribute pico_error_mm already exists"
                )
            values = np.fromfile(stream, "<f4", count)
            attr = obj.data.attributes.new("pico_error_mm", "FLOAT", "POINT")
            attr.data.foreach_set("value", values * 1000)
    scene.frame_set(frame)
    bpy.ops.object.select_all(action="DESELECT")
    obj = scene.objects[peak_mesh]
    obj.select_set(True)
    bpy.context.view_layer.objects.active = obj
    # Work and destination are sibling directories. Relative image paths stay valid.
    result = bpy.ops.wm.save_as_mainfile(
        filepath=str(work / "review.blend"), copy=True, relative_remap=True
    )
    if "FINISHED" not in result:
        raise RuntimeError("Review save cancelled")


if __name__ == "__main__":
    review(Path(sys.argv[1]), Path(sys.argv[2]), int(sys.argv[3]), sys.argv[4])
