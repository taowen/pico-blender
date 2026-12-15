"""Reopen the five-weight fixture in an independent Blender process."""

import json
import sys
from pathlib import Path

import bpy
import numpy as np

folder = Path(sys.argv[1])
peak = json.loads((folder / "performance.json").read_text())["verification"]["peak"]
bpy.ops.wm.open_mainfile(filepath=str(folder / "review.blend"), use_scripts=False)
scene = bpy.context.scene
obj = bpy.context.view_layer.objects.active
assert obj.name == peak["mesh"] and scene.frame_current == peak["frame"]
assert all(len(v.groups) == 4 for v in obj.data.vertices)
errors = obj.data.attributes["pico_error_mm"].data
np.testing.assert_allclose(
    errors[peak["vertex"]].value, peak["error_m"] * 1000, rtol=1e-5
)
assert Path(bpy.path.abspath(bpy.data.images["stripe"].filepath)).is_file()
scene.frame_set(10)
assert obj.data.shape_keys.key_blocks["Flex"].value == 1
assert scene.objects["Stem"].location.x == 1
