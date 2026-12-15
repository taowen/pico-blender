"""Asset-free regression tests for the interchange contract."""

import json
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from cameras import camera, views
from motion import matrix, transforms
from verify import score


class TestPipeline(unittest.TestCase):
    def test_axis(self):
        np.testing.assert_allclose(
            matrix([1, 2, 3, 0, 90, 0]) @ [0, 0, 1, 1], [2, 2, 3, 1], atol=1e-6
        )

    def test_joint(self):
        chain = transforms([[0, 0, 0, 0, 0, 90], [0.2, 0, 0, 0, 0, 0]], [-1, 0])
        np.testing.assert_allclose(chain[1][:3, 3], [0, 0.2, 0], atol=1e-6)

    def test_projection(self):
        for eye in views.values():
            _, projection = camera(eye)
            clip = projection @ [0, 0.203, 0, 1]
            np.testing.assert_allclose(clip[:2], 0, atol=1e-6)
            self.assertGreater(clip[3], 0)

    def test_contract(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp)
            meta = {
                "root": "Root",
                "parts": ["A"],
                "parents": [-1],
                "seconds": 1,
                "hz": 24,
            }
            data = np.zeros((25, 6), dtype="<f4")

            def write():
                (path / "stage.json").write_text(json.dumps(meta))
                data.tofile(path / "choreo.bin")

            write()
            self.assertEqual(score(path)[1].shape, (25, 1, 6))
            data[0, 1] = np.nan
            write()
            with self.assertRaisesRegex(ValueError, "Nonfinite"):
                score(path)
            meta["parents"] = [0]
            write()
            with self.assertRaisesRegex(ValueError, "hierarchy"):
                score(path)
            meta.update(parents=[-1], seconds=2)
            write()
            with self.assertRaisesRegex(ValueError, "size"):
                score(path)
