"""Exercise the whole Blender -> USDZ -> composed stage path in a clean directory."""

import hashlib
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

import numpy as np
from pxr import Usd, UsdGeom

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from actor import export
from editor import stage as stage_actor
from markers import select, timeline
from pico_blender.routes import Interaction
from portal_route import gate_matrix, route, verify_reference
from rehearse import compose, read_track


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
            # Reopen the verified USDZ. Source +X is the viewer-facing direction.
            window = gate_matrix([0.5, 0.1, -2], [1, 0, 0], [0, 1, 0])
            check = route(output, window, 2.0, 0.01, 3)["check"]
            self.assertEqual(
                [c["direction"] for c in check["crossings"]], ["out", "in"]
            )
            self.assertGreater(check["marginM"], 0.0)
            self.assertEqual(check["states"][-1]["state"], "inside")
            with self.assertRaisesRegex(ValueError, "room clearance"):
                route(
                    output,
                    window,
                    2.0,
                    0.01,
                    3,
                    interaction=Interaction(5, 10, 12, 0.1),
                )
            (base / "Sources/Scenes").mkdir(parents=True)
            (base / "fixture.spatialproject").touch()
            scene_path = stage_actor(output, base, "Take")
            verify_reference(base, scene_path, data["assetSha256"])
            with self.assertRaisesRegex(ValueError, "does not match"):
                verify_reference(base, scene_path, "stale")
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
            with self.assertRaises(FileExistsError):
                export(source, "Stem", output)
            track = base / "track.csv"
            track.write_text(
                "frame,x,y,z,qx,qy,qz,qw\n"
                + "".join(f"{i},3,1,-1,0,0,0,1\n" for i in range(5, 16))
            )
            alternate = base / "new.usda"
            compose(asset, alternate, (5, 15), 30, read_track(track, 5, 15))
            for path, xyz in (
                (alternate, [3, 1, -1]),
                (output / "rehearsal.usda", [1, 0.1, -2]),
            ):
                stage = Usd.Stage.Open(str(path))
                stem = stage.GetPrimAtPath("/Performance/Actor/Stem")
                matrix = UsdGeom.XformCache(10).GetLocalToWorldTransform(stem)
                np.testing.assert_allclose(matrix.ExtractTranslation(), xyz, atol=1e-6)
                del stem, stage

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
            info = export(source, "Stem", Path(tmp) / "out")["verification"]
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

    def test_bad_tracking(self):
        with tempfile.TemporaryDirectory() as tmp:
            track = Path(tmp) / "track.csv"
            track.write_text("frame,x,y,z,qx,qy,qz,qw\n1,0,1,2,0,0,0,0\n")
            for end in (1, 2):
                with self.assertRaises(ValueError):
                    list(read_track(track, 1, end))
