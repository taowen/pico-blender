"""Window coordinate system, swept edges and framing in metres."""

import numpy as np


def gate_matrix(center, outward, up):
    """Map Y-up world positions into a window whose +Z faces the viewer."""

    def unit(v):
        length = np.linalg.norm(v)
        if not np.isfinite(length) or length < 1e-8:
            raise ValueError("Invalid gate normal or parallel up vector")
        return np.asarray(v) / length

    z = unit(outward)
    x = unit(np.cross(up, z))
    result = np.eye(4)
    result[:3, :3] = np.stack([x, np.cross(z, x), z])
    result[:3, 3] = -result[:3, :3] @ center
    if not np.isfinite(result).all():
        raise ValueError("Invalid gate center")
    return result


def segments(a, b, half_depth):
    """Farthest radius where an edge cuts either face of the window slab."""
    peak = 0.0
    for plane in (-half_depth, half_depth):
        cut = (a[:, 2] < plane) != (b[:, 2] < plane)
        if cut.any():
            p, q = a[cut], b[cut]
            t = (plane - p[:, 2]) / (q[:, 2] - p[:, 2])
            xy = p[:, :2] + t[:, None] * (q[:, :2] - p[:, :2])
            peak = max(peak, float(np.linalg.norm(xy, axis=1).max()))
    return peak


def extent(points, edges, previous, half_depth):
    if not len(points) or not np.isfinite(points).all():
        raise ValueError("Missing or invalid mesh vertices")
    low, high = points[:, 2].min(), points[:, 2].max()
    peak = 0.0
    if low <= half_depth and high >= -half_depth:
        near = points[np.abs(points[:, 2]) <= half_depth]
        if len(near):
            peak = float(np.linalg.norm(near[:, :2], axis=1).max())
        peak = max(peak, segments(points[edges[0]], points[edges[1]], half_depth))
    if previous is not None:
        if previous.shape != points.shape:
            raise ValueError("Changing topology")
        peak = max(peak, segments(previous, points, half_depth))
    return low, high, peak


def mesh_edges(mesh):
    indices = np.array(mesh.GetFaceVertexIndicesAttr().Get())
    sizes = np.array(mesh.GetFaceVertexCountsAttr().Get())
    end = np.cumsum(sizes) - 1
    nxt = np.roll(indices, -1)
    nxt[end] = indices[end + 1 - sizes]
    return indices, nxt


def required_distance(points, slopes, reach=0.0):
    """Centered pinhole camera. +Z points toward the eye."""
    half_extent = np.abs(points[:, :2]) / slopes
    # Maximize z + |x|/slope over the allowed ball, independently for each plane.
    if reach:
        half_extent += reach * np.hypot(1.0, 1.0 / slopes)
    return float(np.max(points[:, 2] + np.max(half_extent, axis=1)))
