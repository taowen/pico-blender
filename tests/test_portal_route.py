import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from portal_log import analyze
from portal_route import extent, gate_matrix, required_distance


class WindowTests(unittest.TestCase):
    def test_moving_anchor(self):
        gate = gate_matrix([3, 1, -2], [1, 0, 0], [0, 1, 0])
        np.testing.assert_allclose(gate @ [3, 1, -2, 1], [0, 0, 0, 1])
        np.testing.assert_allclose(gate @ [4, 1, -2, 1], [0, 0, 1, 1])
        np.testing.assert_allclose(gate @ [3, 1, -3, 1], [1, 0, 0, 1])
        with self.assertRaises(ValueError):
            gate_matrix([0, 0, 0], [0, 1, 0], [0, -1, 0])

    def test_framing_uses_nearest_point_and_each_axis(self):
        points = np.array([[0.5, 0.1, 1.0], [0.05, 0.4, 1.2], [0.0, 0.0, -4.0]])
        self.assertAlmostEqual(required_distance(points, np.array([1.0, 0.5])), 2.0)

    def test_thin_edge_crossing_without_near_vertices(self):
        points = np.array([[0.4, 0.0, -1.0], [0.8, 0.0, 1.0]])
        lo, hi, r = extent(points, ([0], [1]), None, 0.1)
        self.assertAlmostEqual(r, 0.62)
        self.assertEqual((lo, hi), (-1.0, 1.0))

    def test_fast_tail_between_frames(self):
        a = np.array([[0.32, 0.24, -1.0]])
        b = np.array([[0.32, 0.24, 1.0]])
        self.assertEqual(extent(b, ([], []), None, 0.01)[2], 0.0)
        self.assertAlmostEqual(extent(b, ([], []), a, 0.01)[2], 0.4)
        with self.assertRaises(ValueError):
            extent(b, ([], []), np.vstack([a, a]), 0.01)

    def test_controller_log(self):
        plan = {
            "firstFrame": 5,
            "fps": 10,
            "poses": [None] * 11,
            "tracks": {"Wing": 1},
            "check": {"states": [{"frame": 5}, {"frame": 9}]},
        }
        rows = [
            "skin=Wing resources=[Fly, Fly] index=1",
            "frame=5 time=0 skew=0",
            "frame=10 time=0.5 skew=0",
            "frame=5 time=1.0 skew=0",
        ]
        report = analyze(plan, rows)
        self.assertEqual(report["cyclesSamplingEveryPlannedPhase"], [0])
        self.assertEqual(len(report["warnings"]), 1)
        with self.assertRaises(ValueError):
            analyze(plan, rows + ["frame=9 time=1.1 skew=0"])
        with self.assertRaises(ValueError):
            analyze(plan, rows + ["frame=5 time=0 skew=0"])
        with self.assertRaises(ValueError):
            analyze(dict(plan, tracks={"Wing": 0}), rows)
