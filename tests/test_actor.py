"""Exercise the whole Blender -> USDZ -> verified geometry path in a clean directory."""

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from actor import export
from influences import strongest
from markers import select, timeline


class ActorTests(unittest.TestCase):
    def test_round_trip(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            source = base / "test.blend"
            subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("build_actor.py")),
                    str(source),
                ],
                check=True,
                cwd=base,
            )
            before = hashlib.sha256(source.read_bytes()).digest()
            output = base / "result"
            data = export(source, "Stem", output)
            self.assertEqual(before, hashlib.sha256(source.read_bytes()).digest())
            self.assertEqual(data["frames"], [5, 15])
            self.assertEqual(data["fps"], 30)
            self.assertEqual(data["clips"][0], {"name": "rise", "first": 5, "last": 10})
            self.assertEqual(data["cues"], [{"name": "chime", "frame": 10}])
            stats = data["verification"]
            for key in ("skinned", "shapes", "joints", "textures"):
                self.assertEqual(stats[key], 1)
            self.assertLess(stats["peak"]["error_m"], 1e-5)
            np.testing.assert_allclose(
                np.array(data["rootWorldYUpMeters"][5])[:3, 3], [1, 0.1, -2], atol=1e-6
            )
            self.assertEqual(
                {p.name for p in output.iterdir()}, {"actor.usdz", "performance.json"}
            )
            asset = output / "actor.usdz"
            with ZipFile(asset) as archive:
                self.assertIn("textures/stripe.png", archive.namelist())
            take = export(source, "Stem", base / "clip", clip="fall")
            self.assertEqual(take["frames"], [10, 15])
            self.assertEqual(take["cues"], data["cues"])
            with self.assertRaisesRegex(ValueError, "vertex"):
                export(source, "Stem", base / "too_strict", tolerance=1e-12)
            self.assertFalse((base / "too_strict").exists())
            (base / "stripe.png").unlink()
            with self.assertRaises(subprocess.CalledProcessError):
                export(source, "Stem", base / "missing", review_blend=True)
            self.assertFalse((base / "missing").exists())
            with self.assertRaises(FileExistsError):
                export(source, "Stem", output)

    def test_top_four_delivery(self):
        with tempfile.TemporaryDirectory() as tmp:
            source = Path(tmp) / "weighted.blend"
            subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("build_actor.py")),
                    str(source),
                    "--five",
                ],
                cwd=tmp,
                check=True,
            )
            before = source.read_bytes()
            out = Path(tmp) / "out"
            info = export(source, "Stem", out, review_blend=True)["verification"]
            self.assertEqual(before, source.read_bytes())
            subprocess.run(
                [
                    sys.executable,
                    str(Path(__file__).with_name("check_review.py")),
                    str(out),
                ],
                cwd=tmp,
                check=True,
            )
            self.assertEqual(info["weightChanges"]["trimmedVertices"], 8)
            self.assertEqual(info["maxInfluences"], 4)
            self.assertGreater(info["peak"]["error_m"], 1e-6)

    def test_shared_endpoint_cue(self):
        source = {
            "frames": [1, 9],
            "markers": [(1, "clip:a"), (5, "clip:b"), (5, "cue:ring")],
        }
        self.assertNotIn((5, "cue:ring"), select(source, "a")[2])
        self.assertIn((5, "cue:ring"), select(source, "b")[2])
        with self.assertRaises(ValueError):
            select(source, "missing")

    def test_bad_markers(self):
        for marks in [
            [(6, "clip:late")],
            [(5, "clip:a"), (5, "clip:b")],
            [(5, "clip:a"), (7, "clip:a")],
            [(5, "cue:")],
            [(16, "cue:x")],
        ]:
            with self.assertRaises(ValueError):
                timeline({"frames": [5, 15], "markers": marks})

    def test_top_four(self):
        pairs = [(7, 0.05), (3, 0.25), (1, 0.1), (6, 0.3), (4, 0.2), (2, 0.1)]
        kept, loss = strongest(pairs)
        self.assertEqual([g for g, _ in kept], [6, 3, 4, 1])
        self.assertAlmostEqual(sum(w for _, w in kept), 1)
        self.assertAlmostEqual(loss, 0.15)
        for bad in ([], [(0, 0)], [(1, float("nan"))], [(3, -1)]):
            with self.assertRaises(ValueError):
                strongest(bad)
