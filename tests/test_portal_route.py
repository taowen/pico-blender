import sys
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from pico_blender.routes import Interaction
from pico_blender.transforms import rigid_poses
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

    def test_interaction_contract(self):
        for args in [(2, 2, 3, 0.1), (1, 2, 4, 0.1), (1, 2, 3, float("nan"))]:
            with self.assertRaises(ValueError):
                Interaction(*args).validate(1, 3)
        ball = Interaction(1, 2, 3, 0.2)
        self.assertEqual(ball.radius_at(3), 0.2)
        self.assertEqual(ball.radius_at(3.5), 0)
        self.assertAlmostEqual(
            required_distance(np.array([[0.0, 0.0, 1.0]]), np.ones(2), 0.2),
            1 + 0.2 * np.sqrt(2),
        )

    def test_rejoin_telemetry(self):
        plan = {
            "firstFrame": 5,
            "fps": 10,
            "poses": [None] * 11,
            "interaction": {"start": 6, "release": 9, "rejoin": 12, "radius": 0.2},
            "check": {"states": [{"frame": 5}]},
        }
        rows = [
            "skin=Wing resources=[Fly] index=0",
            "frame=7 time=.2 skew=0 phase=FOLLOW shift=.15",
            "frame=10 time=.5 skew=0 phase=RETURN shift=.1",
            "frame=13 time=.8 skew=0 phase=AUTHORED shift=0",
        ]
        self.assertEqual(analyze(plan, rows)["interaction"]["cyclesWithTarget"], [0])
        analyze(plan, rows, require_follow=True)
        for absent in [
            [r.replace("FOLLOW", "DRIFT") for r in rows],
            [r.split("shift=")[0] + "shift=0" if "shift=" in r else r for r in rows],
        ]:
            analyze(plan, absent)
            with self.assertRaisesRegex(ValueError, "No cycle"):
                analyze(plan, absent, require_follow=True)
        for bad in [
            rows[:-1],
            rows[:3] + [rows[-1] + ".1"],
            [r.replace(".15", ".3") for r in rows],
            [r.replace("RETURN", "FOLLOW") for r in rows],
        ]:
            with self.assertRaises(ValueError):
                analyze(plan, bad)

    def test_reject_perspective_and_reflections(self):
        for i, j in [(3, 0), (0, 0)]:
            m = np.eye(4)
            m[i, j] = -1
            with self.assertRaisesRegex(ValueError, "rigid"):
                list(rigid_poses([m]))
