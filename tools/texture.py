import numpy as np


def connect(stage, base, mesh, shader, kind, uv):
    from pxr import Sdf, UsdGeom, UsdShade, Vt

    T = Sdf.ValueTypeNames
    prim = UsdGeom.PrimvarsAPI(mesh).CreatePrimvar(
        "st", T.TexCoord2fArray, UsdGeom.Tokens.vertex
    )
    prim.Set(Vt.Vec2fArray.FromNumpy(uv))
    read = UsdShade.Shader.Define(stage, base + "Mat/UV")
    read.CreateIdAttr("UsdPrimvarReader_float2")
    read.CreateInput("varname", T.String).Set("st")
    tex = UsdShade.Shader.Define(stage, base + "Mat/BaseColor")
    tex.CreateIdAttr("UsdUVTexture")
    tex.CreateInput("file", T.Asset).Set(Sdf.AssetPath(kind + ".png"))
    tex.CreateInput("st", T.Float2).ConnectToSource(
        read.CreateOutput("result", T.Float2)
    )
    tex.CreateInput("sourceColorSpace", T.Token).Set("sRGB")
    tex.CreateInput("wrapS", T.Token).Set("repeat")
    tex.CreateInput("wrapT", T.Token).Set("clamp")
    shader.GetInput("diffuseColor").ConnectToSource(tex.CreateOutput("rgb", T.Float3))


def read_map(mesh, shader, archive):
    from zipfile import ZipFile

    from pxr import UsdGeom, UsdShade

    src = shader.GetInput("diffuseColor").GetConnectedSource()
    if not src:
        return None
    node = UsdShade.Shader(src[0].GetPrim())
    if node.GetIdAttr().Get() != "UsdUVTexture":
        raise ValueError("Expected USD texture")
    uvsrc = node.GetInput("st").GetConnectedSource()
    key = UsdShade.Shader(uvsrc[0].GetPrim()).GetInput("varname").Get()
    uv = np.array(UsdGeom.PrimvarsAPI(mesh).GetPrimvar(key).ComputeFlattened())
    if uv.shape != (len(mesh.GetPointsAttr().Get()), 2) or not np.isfinite(uv).all():
        raise ValueError("Invalid UV array")
    name = node.GetInput("file").Get().path
    with ZipFile(archive) as z:
        return uv, name, z.read(name)
