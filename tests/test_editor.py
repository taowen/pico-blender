"""Synthetic package metadata exercises failures without installing the Editor."""

import json
import sys
import tempfile
import unittest
from pathlib import Path
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "tools"))
from editor import audit, digest, stage
from influences import strongest


class EditorTests(unittest.TestCase):
    def test_top_four(self):
        pairs = [(7, 0.05), (3, 0.25), (1, 0.1), (6, 0.3), (4, 0.2), (2, 0.1)]
        kept, loss = strongest(pairs)
        self.assertEqual([g for g, _ in kept], [6, 3, 4, 1])
        self.assertAlmostEqual(sum(w for _, w in kept), 1)
        self.assertAlmostEqual(loss, 0.15)
        for bad in ([], [(0, 0)], [(1, float("nan"))], [(3, -1)]):
            with self.assertRaises(ValueError):
                strongest(bad)

    def test_stage_never_overwrites(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            (base / "test.spatialproject").touch()
            (base / "Sources/Scenes").mkdir(parents=True)
            src = base / "actor.usdz"
            src.write_bytes(b"test")
            (base / "performance.json").write_text(
                json.dumps(
                    {
                        "asset": src.name,
                        "assetSha256": digest(src),
                        "verification": {"skinned": 1},
                    }
                )
            )
            self.assertEqual(stage(base, base, "Ray"), "Sources/Scenes/Ray.usda")
            with self.assertRaises(FileExistsError):
                stage(base, base, "Ray")
            src.write_bytes(b"changed")
            with self.assertRaises(ValueError):
                stage(base, base, "Other")

    def test_selected_scene_and_digests(self):
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            bundle = base / "sample.bundle"
            with ZipFile(bundle, "w") as z:
                for k in ("skeleton", "mesh", "scene", "animation"):
                    z.writestr("1." + k + ".data", b"test")
            scenes = base / "sample.scenes.json"
            entry = "Sources/Scenes/Hi.usda"
            source = "Sources/Scenes/Ray.usda"
            scenes.write_text(
                json.dumps(
                    {
                        "scope": "bundle_scenes",
                        "activeScenePath": entry,
                        "scenes": [
                            {
                                "sourcePath": entry,
                                "runtimeSceneKey": "Hi",
                                "entities": [],
                            },
                            {
                                "sourcePath": source,
                                "runtimeSceneKey": "Scenes/Ray",
                                "entities": [
                                    {"path": "Root/Actor"},
                                    {"path": "Root/Actor/Body"},
                                ],
                            },
                        ],
                    }
                )
            )
            (base / "sample.provenance.json").write_text(
                json.dumps(
                    {
                        "bundle": {
                            "entryScene": entry,
                            "digest": {"algorithm": "sha256", "value": digest(bundle)},
                            "scenesDigest": {
                                "algorithm": "sha256",
                                "value": digest(scenes),
                            },
                        },
                        "packageGate": {"status": "pass"},
                    }
                )
            )
            self.assertEqual(audit(bundle, source)["runtimeSceneKey"], "Scenes/Ray")
            with self.assertRaises(ValueError):
                audit(bundle, entry)
            apk = base / "sample.apk"
            with ZipFile(apk, "w") as z:
                z.writestr("assets/sample.bundle", b"stale")
            with self.assertRaises(ValueError):
                audit(bundle, source, apk=apk)
            scenes.write_text("{}")
            with self.assertRaises(ValueError):
                audit(bundle, source)
