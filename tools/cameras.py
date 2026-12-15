"""Desktop review cameras in metres. Floor origin is a test assumption."""

from math import radians, tan

import numpy as np

views = {
    "seated": (0, 1.20, 0),
    "standing": (0, 1.65, 0),
    "left": (-0.60, 1.48, 0),
    "right": (0.60, 1.48, 0),
    "near": (0, 1.42, -0.35),
}


def camera(eye, fov=36, aspect=16 / 9, focus=(0, 0.203, 0), origin=(0, 1.24, -1.27)):
    eye = np.asarray(eye) - np.asarray(origin)

    def unit(x):
        return x / np.linalg.norm(x)

    front = unit(np.asarray(focus) - eye)
    right = unit(np.cross(front, [0, 1, 0]))
    up = np.cross(right, front)
    view = np.eye(4)
    view[:3, :3] = [right, up, front]
    view[:3, 3] = -view[:3, :3] @ eye
    focal = 1 / tan(radians(fov / 2))
    projection = np.array(
        [[focal / aspect, 0, 0, 0], [0, focal, 0, 0], [0, 0, 1, -0.10], [0, 0, 1, 0]]
    )
    return eye, projection @ view
