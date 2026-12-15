"""Blender-only worker. Never load the external pxr module in this process."""

import json
import sys
from pathlib import Path

import bpy
import numpy as np
from influences import prepare
from markers import select
from mathutils import Matrix


def sample(source, rig_name, folder, limit, clip):
    bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False)
    scene = bpy.context.scene
    arm = scene.objects[rig_name]
    if (
        arm.type != "ARMATURE"
        or arm.parent
        or arm.constraints
        or arm.animation_data
        and arm.animation_data.drivers
    ):
        raise ValueError("Use an unparented armature with baked object motion")
    if scene.unit_settings.scale_length != 1 or scene.frame_start < 0:
        raise ValueError("Use metre units, scale 1 and nonnegative frame numbers")
    if scene.render.fps_base != 1:
        raise ValueError("Use an integer frame rate")
    objects = [arm, *arm.children_recursive]
    meshes = []
    for ob in objects:
        if ob.type not in ("MESH", "EMPTY") and ob != arm:
            raise ValueError(f"{ob.name}: convert to mesh or move outside the rig")
        if ob.hide_render or ob.hide_viewport or not ob.visible_get():
            raise ValueError(f"{ob.name}: enable visibility")
        if ob.type != "MESH":
            continue
        meshes.append(ob)
        for material in ob.data.materials:
            if not material or not material.use_nodes:
                continue
            for node in material.node_tree.nodes:
                if node.type != "TEX_IMAGE" or not any(
                    s.is_linked for s in node.outputs
                ):
                    continue
                image = node.image
                if not image or (
                    not image.packed_file
                    and (
                        image.source != "FILE"
                        or not Path(
                            bpy.path.abspath(image.filepath, library=image.library)
                        ).is_file()
                    )
                ):
                    raise ValueError(
                        f"{ob.name}: save or pack the texture on {node.name}"
                    )
        if not len(ob.data.vertices):
            raise ValueError(f"{ob.name}: empty mesh")
        for mod in ob.modifiers:
            if (
                mod.type != "ARMATURE"
                or mod.object != arm
                or not mod.show_viewport
                or not mod.show_render
            ):
                raise ValueError(
                    f"{ob.name}: apply non-rig modifiers and check visibility"
                )
    if not meshes or not any(o.modifiers for o in meshes):
        raise ValueError("Parent at least one skinned mesh to the armature")
    markers = sorted(
        (m.frame, m.name)
        for m in scene.timeline_markers
        if m.name.startswith(("clip:", "cue:"))
    )
    if clip:
        first, last, markers = select(
            {"frames": [scene.frame_start, scene.frame_end], "markers": markers}, clip
        )
        scene.frame_start, scene.frame_end = first, last
    frames = range(scene.frame_start, scene.frame_end + 1)
    names = {o.name: len(o.data.vertices) for o in meshes}
    size = len(frames) * sum(names.values()) * 12
    if size > limit:
        raise ValueError(
            f"Reference cache needs {size} bytes. Shorten the take or raise --cache-mib"
        )
    # Keep one frame of evaluated world geometry in RAM. Do this before
    # removing object motion so world-dependent constraints cannot pass silently.
    basis = np.array([[1, 0, 0], [0, 0, 1], [0, -1, 0]])
    roots = []
    with (folder / "world.f32").open("wb") as stream:
        for frame in frames:
            scene.frame_set(frame)
            deps = bpy.context.evaluated_depsgraph_get()
            matrix = np.array(arm.evaluated_get(deps).matrix_world)
            rot = matrix[:3, :3]
            if (
                not np.allclose(rot.T @ rot, np.eye(3), atol=1e-5)
                or np.linalg.det(rot) < 0
            ):
                raise ValueError(f"frame {frame}: apply armature scale")
            root = np.eye(4)
            root[:3, :3] = basis @ rot @ basis.T
            root[:3, 3] = basis @ matrix[:3, 3]
            roots.append(root.tolist())
            for ob in meshes:
                obj = ob.evaluated_get(deps)
                if (
                    obj.hide_render
                    or obj.hide_viewport
                    or len(obj.data.vertices) != names[ob.name]
                ):
                    raise ValueError(
                        f"{ob.name} frame {frame}: changing visibility or topology"
                    )
                co = np.empty(3 * names[ob.name], np.float32)
                obj.data.vertices.foreach_get("co", co)
                m = np.array(obj.matrix_world)
                points = (co.reshape(-1, 3) @ m[:3, :3].T + m[:3, 3]) @ basis.T
                points.astype("<f4").tofile(stream)
    data = {
        "weightChanges": prepare(meshes, arm),
        "meshes": names,
        "frames": [frames.start, frames[-1]],
        "fps": scene.render.fps,
        "markers": markers,
        "roots": roots,
        "rig": rig_name,
        "skins": sum(bool(o.modifiers) for o in meshes),
        "shapes": sum(
            len(o.data.shape_keys.key_blocks) - 1 for o in meshes if o.data.shape_keys
        ),
    }
    (folder / "source.json").write_text(json.dumps(data), encoding="utf8")
    # Keep pose-bone animation. Only remove object-space channels in this worker.
    anim = arm.animation_data
    if anim and anim.nla_tracks:
        raise ValueError("Bake NLA to one action in a delivery copy")
    if anim and anim.action:
        if anim.action.is_action_layered and len(anim.action.slots) != 1:
            raise ValueError("Give the rig its own action slot")
        for curve in list(anim.action.fcurves):
            if curve.data_path.startswith(("location", "rotation_", "scale", "delta_")):
                anim.action.fcurves.remove(curve)
    arm.delta_location = (0, 0, 0)
    arm.delta_rotation_euler = (0, 0, 0)
    arm.delta_rotation_quaternion = (1, 0, 0, 0)
    arm.delta_scale = (1, 1, 1)
    arm.matrix_world = Matrix.Identity(4)
    scene.frame_set(frames.start)
    bpy.ops.object.select_all(action="DESELECT")
    for ob in objects:
        ob.select_set(True)
    result = bpy.ops.wm.usd_export(
        filepath=str(folder / "actor.usdz"),
        selected_objects_only=True,
        export_animation=True,
        convert_orientation=True,
        export_armatures=True,
        export_shapekeys=True,
        generate_materialx_network=False,
        export_textures=True,
        export_custom_properties=True,
        author_blender_name=True,
        allow_unicode=False,
        export_hair=False,
        export_lights=False,
        export_cameras=False,
    )
    if "FINISHED" not in result:
        raise RuntimeError("USD export cancelled")


if __name__ == "__main__":
    sample(
        Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
    )
