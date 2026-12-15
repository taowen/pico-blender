"""Minimal independent Blender fixture, created only in a test directory."""

import sys
from pathlib import Path

import bpy

out = Path(sys.argv[1])
bpy.ops.wm.read_factory_settings(use_empty=True)
scene = bpy.context.scene
scene.frame_start, scene.frame_end = 5, 15
scene.render.fps = 30
scene.timeline_markers.new("clip:rise", frame=5)
scene.timeline_markers.new("clip:fall", frame=10)
scene.timeline_markers.new("cue:chime", frame=10)
bpy.ops.object.armature_add()
arm = bpy.context.object
arm.name = "Stem"
multi = "--five" in sys.argv
if multi:
    bpy.ops.object.mode_set(mode="EDIT")
    for i in range(4):
        bone = arm.data.edit_bones.new(f"Sibling{i}")
        bone.head = (0, 0, 0)
        bone.tail = (0, 0, 1)
    bpy.ops.object.mode_set(mode="OBJECT")
joint = arm.pose.bones[0]
joint.rotation_mode = "XYZ"
bpy.ops.mesh.primitive_cube_add(size=0.3)
obj = bpy.context.object
obj.parent = arm
obj.vertex_groups.new(name=joint.name).add(range(8), 1.0, "REPLACE")
if multi:
    for i in range(4):
        obj.vertex_groups.new(name=f"Sibling{i}").add(range(8), 0.0001, "REPLACE")
obj.modifiers.new("Skin", "ARMATURE").object = arm
obj.shape_key_add(name="Basis")
key = obj.shape_key_add(name="Flex")
key.data[0].co.x += 0.07
mat = bpy.data.materials.new("Pigment")
obj.data.materials.append(mat)
mat.use_nodes = True
node = mat.node_tree.nodes.new("ShaderNodeTexImage")
image = bpy.data.images.new("stripe", width=4, height=4)
image.pixels[:] = [1, 0.2, 0.1, 1, 0.1, 0.3, 0.8, 1] * 8
image.filepath_raw = str(out.parent / "stripe.png")
image.file_format = "PNG"
image.save()
node.image = image
mat.node_tree.links.new(
    node.outputs["Color"], mat.node_tree.nodes["Principled BSDF"].inputs["Base Color"]
)
for frame, t in [(5, 0.0), (10, 1.0), (15, 0.0)]:
    arm.location = (t, 2, 0.1)
    arm.rotation_euler.z = t * 0.6
    arm.keyframe_insert("location", frame=frame)
    arm.keyframe_insert("rotation_euler", frame=frame)
    key.value = t
    key.keyframe_insert("value", frame=frame)
    joint.rotation_euler.x = 0.72 * t
    joint.keyframe_insert("rotation_euler", frame=frame)
scene.frame_set(10)
bpy.ops.wm.save_as_mainfile(filepath=str(out))
