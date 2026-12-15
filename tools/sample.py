"""Read a user-owned Blender collection in an isolated process."""

import json
import sys
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix
from motion import matrix

basis = Matrix(((1, 0, 0), (0, 0, 1), (0, -1, 0)))


def sample(obj, scale, prev):
    world = obj.matrix_world
    r = basis @ world.to_3x3() @ basis.transposed()
    if r.determinant() < 0 or not np.allclose(
        np.asarray(r.transposed() @ r), np.eye(3), atol=1e-5
    ):
        raise ValueError(f"{obj.name}: apply scale and remove shear")
    rot = r.to_euler("ZXY", prev) if prev is not None else r.to_euler("ZXY")
    row = np.asarray(
        [*(basis @ world.translation * scale), *np.degrees(tuple(rot))], dtype="<f4"
    )
    if not np.allclose(matrix(row)[:3, :3], np.asarray(r), atol=1e-5):
        raise ValueError("Rotation cannot be represented at float32 precision")
    return row, rot


def geometry(obj, key, scale):
    if obj.data.shape_keys or obj.modifiers or obj.data.animation_data:
        raise ValueError(f"{obj.name}: use a rigid export copy with applied modifiers")
    mesh = obj.data
    mesh.calc_loop_triangles()
    if not mesh.loop_triangles:
        raise ValueError("Empty mesh " + obj.name)
    parts = []
    for slot in sorted({t.material_index for t in mesh.loop_triangles}):
        mat = (
            obj.material_slots[slot].material
            if slot < len(obj.material_slots)
            else None
        )
        if not mat or not mat.use_nodes:
            raise ValueError("Assign a Principled material to " + obj.name)
        output = next(
            n
            for n in mat.node_tree.nodes
            if n.type == "OUTPUT_MATERIAL" and n.is_active_output
        )
        node = output.inputs["Surface"].links[0].from_node
        if node.type != "BSDF_PRINCIPLED" or mat.node_tree.animation_data:
            raise ValueError("Use a static Principled BSDF")
        inputs = node.inputs
        if (
            any(i.is_linked and i.name != "Base Color" for i in inputs)
            or inputs["Alpha"].default_value != 1
        ):
            raise ValueError(
                "Bake shader networks first. Only opaque base color textures supported."
            )
        color = inputs["Base Color"]
        texture = None
        if color.is_linked:
            image_node = color.links[0].from_node
            if image_node.type != "TEX_IMAGE" or image_node.inputs["Vector"].is_linked:
                raise ValueError("Use a directly connected Image Texture and render UV")
            image = image_node.image
            if image.is_dirty or image.colorspace_settings.name != "sRGB":
                raise ValueError("Save a clean sRGB PNG")
            raw = (
                image.packed_file.data
                if image.packed_file
                else Path(
                    bpy.path.abspath(image.filepath, library=image.library)
                ).read_bytes()
            )
            if not raw.startswith(b"\x89PNG"):
                raise ValueError("Expected PNG")
            texture = f"{key}_map{slot}"
            Path(texture + ".png").write_bytes(raw)
            uv_layer = next(u for u in mesh.uv_layers if u.active_render)
        finish = {
            "color": list(color.default_value[:3]),
            "roughness": inputs["Roughness"].default_value,
            "metallic": inputs["Metallic"].default_value,
            "emission": [
                x * inputs["Emission Strength"].default_value
                for x in inputs["Emission Color"].default_value[:3]
            ],
        }
        p, n, f, uv = [], [], [], []
        ids = {}
        for tri in mesh.loop_triangles:
            if tri.material_index != slot:
                continue
            face = []
            for i in tri.loops:
                v = mesh.loops[i].vertex_index
                normal = tuple(basis @ mesh.corner_normals[i].vector)
                st = tuple(uv_layer.data[i].uv) if texture else ()
                token = (v, normal, st)
                if token not in ids:
                    ids[token] = len(p)
                    p.append(tuple((basis @ mesh.vertices[v].co) * scale))
                    n.append(normal)
                    if texture:
                        uv.append(st)
                face.append(ids[token])
            f.append(face)
        parts.append({"mesh": [p, n, f, uv], "finish": finish, "texture": texture})
    return parts


def main(source, collection, root, position):
    bpy.ops.wm.open_mainfile(filepath=source)
    scene = bpy.context.scene
    scene.render.use_simplify = False
    scene.frame_set(scene.frame_start)
    scale = scene.unit_settings.scale_length
    hz = scene.render.fps
    length = scene.frame_end - scene.frame_start
    if (
        scene.render.fps_base != 1
        or not 1 <= hz <= 240
        or length % hz
        or not 1 <= length // hz <= 600
    ):
        raise ValueError(
            "Use integer fps and include the end sample at start + seconds * fps"
        )
    objects = sorted(
        (
            o
            for o in bpy.data.collections[collection].all_objects
            if o.type == "MESH" and not o.hide_render
        ),
        key=lambda o: o.name,
    )
    base = bpy.data.objects[root]
    objects.remove(base)
    if not objects:
        raise ValueError("At least one moving mesh required")
    keys = ["Root"] + [f"Part{i:03d}" for i in range(len(objects))]
    data = {k: geometry(o, k, scale) for k, o in zip(keys, [base, *objects])}
    prior = [None] * len(objects)
    with open("choreo.bin", "wb") as stream:
        for frame in range(scene.frame_start, scene.frame_end + 1):
            scene.frame_set(frame)
            if not np.allclose(base.matrix_world, np.eye(4), atol=1e-6):
                raise ValueError("Root must stay at identity")
            for i, o in enumerate(objects):
                row, prior[i] = sample(o, scale, prior[i])
                stream.write(row.tobytes())
    score = {
        "root": keys[0],
        "parts": keys[1:],
        "parents": [-1] * len(objects),
        "hz": hz,
        "seconds": length // hz,
        "position": list(map(float, position)),
    }
    Path("stage.json").write_text(json.dumps(score, allow_nan=False))
    Path("geometry.json").write_text(json.dumps(data, allow_nan=False))


if __name__ == "__main__":
    main(*sys.argv[1:4], sys.argv[4:])
