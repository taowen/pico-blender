import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from portal import clearance, transfer


class PortalTests(unittest.TestCase):
    def test_skin_jump_with_identical_anchor(self):
        a = np.eye(4)
        v = np.zeros((2, 3))
        w = v.copy()
        w[1, 0] = .04
        result = transfer((a, v), (a, w))
        self.assertEqual(result["skin_m"], .04)
        self.assertEqual(result["origin_m"], 0)

    def test_turn_and_offset(self):
        a = np.eye(4)
        v = np.zeros((2, 3))
        b = np.diag([-1., -1., 1., 1.])
        b[0, 3] = .1
        result = transfer((a, v), (b, v))
        self.assertEqual(result["angle_deg"], 180)
        self.assertEqual(result["origin_m"], .1)

    def test_matching_float_rotations(self):
        a = np.eye(4)
        a[0, 0] -= 1e-7
        v = np.zeros((2, 3))
        self.assertEqual(transfer((a, v), (a, v))["angle_deg"], 0)

    def test_slab(self):
        v = np.array([[.3, .02, .4], [3, -.2, 4]])
        self.assertAlmostEqual(clearance(v, .45, .03), -.05)
        self.assertIsNone(clearance(v, .45, .01))

    def test_different_topology(self):
        with self.assertRaises(ValueError):
            transfer((np.eye(4), np.zeros((2, 3))), (np.eye(4), np.zeros((3, 3))))
