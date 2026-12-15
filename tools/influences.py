"""PICO Spatial 6.3 editor delivery limits; kept free of bpy and pxr."""

import math


def strongest(pairs):
    """Keep at most four nonzero (group index, weight) pairs, stable on ties."""
    if any(not math.isfinite(w) or w < 0 for _, w in pairs):
        raise ValueError("Invalid bone weight")
    ranked = sorted(
        ((i, w) for i, w in pairs if w > 0), key=lambda pair: (-pair[1], pair[0])
    )
    total = sum(w for _, w in ranked[:4])
    if not total:
        raise ValueError("No positive deform weight")
    return [(i, w / total) for i, w in ranked[:4]], sum(w for _, w in ranked[4:])


def prepare(meshes, arm):
    # Called AFTER sampling the original world geometry, in the disposable worker.
    deform = {bone.name for bone in arm.data.bones if bone.use_deform}
    stats = {"trimmedVertices": 0, "normalizedVertices": 0, "maxDroppedWeight": 0.0}
    for obj in meshes:
        if not obj.modifiers:
            continue
        groups = {g.index: g for g in obj.vertex_groups if g.name in deform}
        if obj.data.users > 1:
            obj.data = obj.data.copy()
        for vertex in obj.data.vertices:
            pairs = [(g.group, g.weight) for g in vertex.groups if g.group in groups]
            try:
                kept, dropped = strongest(pairs)
            except ValueError as error:
                raise ValueError(
                    f"{obj.name} vertex {vertex.index}: {error}"
                ) from error
            normalize = abs(sum(w for _, w in pairs) - 1) > 1e-6
            if not dropped and not normalize:
                continue
            if dropped > stats["maxDroppedWeight"]:
                stats.update(
                    maxDroppedWeight=dropped, mesh=obj.name, vertex=vertex.index
                )
            stats["trimmedVertices"] += int(dropped > 0)
            stats["normalizedVertices"] += int(normalize)
            weights = dict(kept)
            index = vertex.index
            for group, _ in pairs:
                if group in weights:
                    groups[group].add([index], weights[group], "REPLACE")
                else:
                    groups[group].remove([index])
    return stats
