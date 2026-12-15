"""Rigid column-vector matrices in metres to USD poses with continuous quaternion signs."""

import numpy as np
from pxr import Gf


def rigid_poses(matrices, basis=None):
    previous = None
    for matrix in matrices:
        local = np.asarray(matrix, dtype=float)
        if local.shape != (4, 4):
            raise ValueError("Expected a 4x4 actor transform")
        if basis is not None:
            local = basis @ local
        r = local[:3, :3]
        if (
            not np.isfinite(local).all()
            or not np.allclose(local[3], [0, 0, 0, 1], atol=1e-7, rtol=0)
            or np.linalg.det(r) < 0
            or not np.allclose(r.T @ r, np.eye(3), atol=1e-5)
        ):
            raise ValueError("Expected rigid actor transforms")
        m = Gf.Matrix4d(local.T.tolist())
        q = m.ExtractRotationQuat().GetNormalized()
        if previous is not None and Gf.Dot(previous, q) < 0:
            q = -q
        yield m.ExtractTranslation(), q
        previous = q
