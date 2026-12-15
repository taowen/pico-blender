from math import cos, radians, sin

import numpy as np


def matrix(row):
    mat = np.eye(4)
    mat[:3, 3] = row[:3]
    for i in [1, 0, 2]:
        a = radians(row[i + 3])
        j, k = (i + 1) % 3, (i + 2) % 3
        r = np.eye(4)
        r[j, j] = r[k, k] = cos(a)
        r[j, k] = -sin(a)
        r[k, j] = sin(a)
        mat = mat @ r
    return mat


def transforms(rows, parents=()):
    ms = []
    for i, row in enumerate(rows):
        m = matrix(row)
        if i < len(parents) and parents[i] >= 0:
            m = ms[parents[i]] @ m
        ms.append(m)
    return ms
