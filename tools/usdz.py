"""Shared indexed mesh to USDZ writer. One package per independently moving group."""

import numpy as np
import texture
from pxr import Gf, Sdf, Usd, UsdGeom, UsdShade, UsdUtils, Vt


def export(groups, dest, finishes, maps):
    count = 0
    for key, mats in groups.items():
        st = Usd.Stage.CreateNew(key + ".usdc")
        UsdGeom.SetStageUpAxis(st, UsdGeom.Tokens.y)
        UsdGeom.SetStageMetersPerUnit(st, 1)
        st.SetDefaultPrim(UsdGeom.Xform.Define(st, "/" + key).GetPrim())
        for i, (name, record) in enumerate(mats.items()):
            p, n, f = record[:3]
            base = "/" + key + "/Part" + str(i)
            kind = maps.get((key, name))
            if kind:
                uv = np.asarray(record[3], dtype="f4")
            mesh = UsdGeom.Mesh.Define(st, base)
            mesh.CreatePointsAttr(Vt.Vec3fArray.FromNumpy(np.array(p, np.float32)))
            mesh.CreateNormalsAttr(Vt.Vec3fArray.FromNumpy(np.array(n, np.float32)))
            mesh.SetNormalsInterpolation("vertex")
            mesh.CreateFaceVertexCountsAttr([3] * len(f))
            mesh.CreateFaceVertexIndicesAttr(np.array(f).flatten().tolist())
            mesh.CreateDoubleSidedAttr(True)
            mesh.CreateSubdivisionSchemeAttr("none")
            mesh.CreateExtentAttr(
                UsdGeom.PointBased.ComputeExtent(mesh.GetPointsAttr().Get())
            )
            mat = UsdShade.Material.Define(st, base + "Mat")
            sh = UsdShade.Shader.Define(st, base + "Mat/PBR")
            sh.CreateIdAttr("UsdPreviewSurface")
            finish = finishes[key, name]
            color, rough, emission = (
                finish["color"],
                finish["roughness"],
                finish["emission"],
            )
            mesh.GetPrim().SetCustomDataByKey("sourceMaterial", name)
            sh.CreateInput("metallic", Sdf.ValueTypeNames.Float).Set(finish["metallic"])
            # On PICO 6.3 the constant tints the connected sRGB map too.
            # Our texture already contains the full base colour.
            if kind:
                color = (1.0, 1.0, 1.0)
            sh.CreateInput("diffuseColor", Sdf.ValueTypeNames.Color3f).Set(
                Gf.Vec3f(*color)
            )
            sh.CreateInput("roughness", Sdf.ValueTypeNames.Float).Set(rough)
            sh.CreateInput("emissiveColor", Sdf.ValueTypeNames.Color3f).Set(
                Gf.Vec3f(*map(float, emission))
            )
            if kind:
                texture.connect(st, base, mesh, sh, kind, uv)
            mat.CreateSurfaceOutput().ConnectToSource(sh.ConnectableAPI(), "surface")
            UsdShade.MaterialBindingAPI.Apply(mesh.GetPrim()).Bind(mat)
            count += len(f)
        st.GetRootLayer().Save()
        del st
        if not UsdUtils.CreateNewUsdzPackage(
            Sdf.AssetPath(key + ".usdc"), str(dest / (key + ".usdz"))
        ):
            raise RuntimeError(key)
        check = Usd.Stage.Open(str(dest / (key + ".usdz")))
        assert check.GetDefaultPrim()
        del check
    return count
