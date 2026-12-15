"""Single source of truth for in-place and composed USD skinning."""

import numpy as np
from pxr import Usd, UsdGeom, UsdSkel


def deform(target, query, frame, points, transforms=None):
    if target.HasBlendShapes():
        shape = UsdSkel.BlendShapeQuery(UsdSkel.BindingAPI(target.GetPrim()))
        weights = query.GetAnimQuery().ComputeBlendShapeWeights(frame)
        mapper = target.GetBlendShapeMapper()
        if mapper:
            weights = mapper.Remap(weights)
        if not shape.ComputeDeformedPoints(
            *shape.ComputeSubShapeWeights(weights),
            shape.ComputeBlendShapePointIndices(),
            shape.ComputeSubShapePointOffsets(),
            points,
        ):
            raise ValueError("Could not evaluate blend shapes")
    if not target.ComputeSkinnedPoints(
        query.ComputeSkinningTransforms(frame) if transforms is None else transforms,
        points,
        frame,
    ):
        raise ValueError(f"Could not skin {target.GetPrim().GetPath()} at {frame}")


class Rig:
    """Keep the stage and skinning cache alive for all samples of one take."""

    def __init__(self, stage):
        self.stage = stage
        prims = list(stage.Traverse())
        roots = [UsdSkel.Root(p) for p in prims if p.IsA(UsdSkel.Root)]
        skeletons = [p for p in prims if p.IsA(UsdSkel.Skeleton)]
        if len(roots) != 1 or len(skeletons) != 1:
            raise ValueError("Expected one rig per USDZ")
        cache = UsdSkel.Cache()
        cache.Populate(roots[0], Usd.PrimDefaultPredicate)
        bindings = cache.ComputeSkelBindings(roots[0], Usd.PrimDefaultPredicate)
        if len(bindings) != 1:
            raise ValueError("Missing or ambiguous binding")
        query = cache.GetSkelQuery(bindings[0].GetSkeleton())
        targets = {t.GetPrim().GetPath(): t for t in bindings[0].GetSkinningTargets()}

        if not query.GetAnimQuery() or not targets:
            raise ValueError("Missing animation or skinning targets")
        self.cache = cache
        self.query = query
        self.targets = targets
        self.prims = prims
        self.meshes = [UsdGeom.Mesh(p) for p in prims if p.IsA(UsdGeom.Mesh)]
        if not self.meshes:
            raise ValueError("No actor geometry")

    def sample(self, frame):
        return Frame(self, frame)


class Frame:
    def __init__(self, rig, time):
        self.rig = rig
        self.time = time
        self.xf = UsdGeom.XformCache(time)
        self.transforms = rig.query.ComputeSkinningTransforms(time)

    def points(self, mesh, outer=None):
        prim = mesh.GetPrim()
        points = mesh.GetPointsAttr().Get(self.time)
        if not points or mesh.ComputeVisibility(self.time) == "invisible":
            raise ValueError(f"Empty or hidden mesh {mesh.GetPath()} at {self.time}")
        target = self.rig.targets.get(prim.GetPath())
        if target:
            deform(target, self.rig.query, self.time, points, self.transforms)
            prim = self.rig.query.GetPrim()
        world = np.array(self.xf.GetLocalToWorldTransform(prim)).T
        if outer is not None:
            world = outer @ world
        return np.asarray(points) @ world[:3, :3].T + world[:3, 3]
