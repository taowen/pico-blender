"""Stage a single animated actor and check an official Spatial Editor delivery."""

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from collections import Counter
from pathlib import Path
from zipfile import ZipFile


def digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def read(path):
    return json.loads(path.read_text(encoding="utf-8-sig"))


def stage(folder, project, name):
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*", name):
        raise ValueError("Choose an ASCII scene identifier")
    sources = project / "Sources"
    if (
        len(list(project.glob("*.spatialproject"))) != 1
        or not (sources / "Scenes").is_dir()
    ):
        raise ValueError("Use an initialized Spatial Editor project directory")
    actor = folder / "actor.usdz"
    data = read(folder / "performance.json")
    if data["asset"] != actor.name or not data["verification"]["skinned"]:
        raise ValueError("Use a verified actor delivery")
    if data.get("assetSha256") and digest(actor) != data["assetSha256"]:
        raise ValueError("Actor changed since verification")
    target = sources / "Actors" / (name + ".usdz")
    scene = sources / "Scenes" / (name + ".usda")
    if scene.exists() or target.exists():
        raise FileExistsError("Choose a fresh name: existing scene or actor")
    target.parent.mkdir(exist_ok=True)
    with actor.open("rb") as src, target.open("xb") as dst:
        shutil.copyfileobj(src, dst)
    # Keep the body in place. The host owns the outer transform.
    with scene.open("x", encoding="utf8", newline="\n") as out:
        out.write(
            f"""#usda 1.0
(
    defaultPrim = "Root"
    metersPerUnit = 1
    upAxis = "Y"
)
def Xform "Root" {{
    def Xform "Actor" (
        prepend references = @../Actors/{name}.usdz@
    ) {{
    }}
}}
"""
        )
    return scene.relative_to(project).as_posix()


def audit(bundle, source, actor_path="Root/Actor", sidecars=None, apk=None):
    base = (sidecars or bundle.parent) / bundle.stem
    manifest = base.with_name(base.name + ".scenes.json")
    provenance = read(base.with_name(base.name + ".provenance.json"))
    info = provenance["bundle"]
    if provenance["packageGate"]["status"] != "pass":
        raise ValueError("Editor package gate did not pass")
    for path, field in [(bundle, "digest"), (manifest, "scenesDigest")]:
        expected = info[field]
        if expected["algorithm"] != "sha256" or digest(path) != expected["value"]:
            raise ValueError(f"Wrong or stale file: {path.name}")
    inventory = read(manifest)
    if (
        inventory["scope"] != "bundle_scenes"
        or inventory["activeScenePath"] != info["entryScene"]
    ):
        raise ValueError("Inconsistent scene inventory")
    scenes = inventory["scenes"]
    matches = [s for s in scenes if s["sourcePath"] == source]
    if len(matches) != 1:
        raise ValueError(
            f"Select one exact sourcePath from {[s['sourcePath'] for s in scenes]}"
        )
    scene = matches[0]
    key = scene.get("runtimeSceneKey")
    if not key or sum(s.get("runtimeSceneKey") == key for s in scenes) != 1:
        raise ValueError("Missing or ambiguous runtimeSceneKey")
    entities = scene["entities"]
    if any(
        e.get("active") is False
        for e in entities
        if e["path"] == actor_path or actor_path.startswith(e["path"] + "/")
    ):
        raise ValueError(f"{actor_path}: inactive actor or ancestor")
    if len([e for e in entities if e["path"] == actor_path]) != 1:
        raise ValueError(f"{source}: expected one actor at {actor_path}")
    children = [e for e in entities if e["path"].startswith(actor_path + "/")]
    if not children:
        raise ValueError("Actor has no descendants: check the USD reference")
    materials = sorted(
        {
            m["path"]
            for e in children
            for m in e.get("resources", {}).get("materials", [])
        }
    )
    if len({e["path"] for e in children}) != len(children):
        raise ValueError("Duplicate actor descendant path")
    # These are archive-wide counts, never evidence of per-entity playback.
    with ZipFile(bundle) as archive:
        resources = Counter(
            n.split(".")[-2] for n in archive.namelist() if n.endswith(".data")
        )
    for kind in ("mesh", "skeleton", "animation", "scene"):
        if not resources[kind]:
            raise ValueError(
                f"Missing {kind} payloads (expected Editor 6.3 ZIP layout)"
            )
    if apk:
        with ZipFile(apk) as archive, archive.open("assets/" + bundle.name) as stream:
            if (
                hashlib.file_digest(stream, "sha256").hexdigest()
                != info["digest"]["value"]
            ):
                raise ValueError("APK contains a different bundle")
    return {
        "assetUri": "asset://" + bundle.name,
        "sourcePath": source,
        "runtimeSceneKey": key,
        "entryScene": info["entryScene"],
        "isEntry": source == info["entryScene"],
        "actorPath": actor_path,
        "descendants": len(children),
        "materials": materials,
        "bundleResources": dict(resources),
        "sha256": info["digest"]["value"],
        "apkChecked": bool(apk),
        "warnings": provenance.get("warnings", [])
        + inventory.get("warnings", [])
        + scene.get("warnings", []),
    }


def pack(project, bundle, source):
    if bundle.suffix != ".bundle" or not re.fullmatch(
        "[A-Za-z][A-Za-z0-9_]*", bundle.stem
    ):
        raise ValueError("Use an ASCII bundle name with .bundle extension")
    if any(bundle.parent.glob(bundle.stem + ".*")):
        raise FileExistsError("Use a new bundle basename")
    cli = shutil.which("pico-cli")
    if not cli:
        raise RuntimeError("Install pico-cli and Spatial Editor before packing")
    bundle.parent.mkdir(exist_ok=True, parents=True)
    # Include the project's entry scene even if we want a different scene.
    projects = list(project.glob("*.spatialproject"))
    if len(projects) != 1:
        raise ValueError("Select one Spatial Editor project directory")
    entry = read(projects[0])["scene"]
    selected = list(dict.fromkeys([entry, source]))
    for scene in selected:
        if (
            not re.fullmatch(
                r"Sources/Scenes/(?:[A-Za-z0-9_]+/)*[A-Za-z0-9_]+\.usda", scene
            )
            or not (project / scene).is_file()
        ):
            raise ValueError(f"Select an existing ASCII scene path: {scene}")
    result = subprocess.run(
        [
            cli,
            "editor",
            "pack",
            "--project",
            str(project.resolve()),
            "--scene-files",
            ",".join(selected),
            "--output-path",
            str(bundle.resolve()),
            "--bundle-name",
            bundle.stem,
            "--format",
            "json",
        ],
        check=False,
        capture_output=True,
        text=True,
        encoding="utf8",
        errors="replace",
    )
    if result.returncode:
        raise RuntimeError(
            f"Editor pack failed: {result.stdout[-1800:]} {result.stderr[-600:]}"
        )
    return audit(bundle, source)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    subs = p.add_subparsers(dest="cmd", required=True)
    s = subs.add_parser("stage")
    s.add_argument("folder", type=Path)
    s.add_argument("project", type=Path)
    s.add_argument("name")
    b = subs.add_parser("pack")
    b.add_argument("project", type=Path)
    b.add_argument("bundle", type=Path)
    b.add_argument("source")
    a = subs.add_parser("audit")
    a.add_argument("bundle", type=Path)
    a.add_argument("source")
    a.add_argument("--actor-path", default="Root/Actor")
    a.add_argument("--sidecars", type=Path)
    a.add_argument("--apk", type=Path)
    args = vars(p.parse_args())
    command = args.pop("cmd")
    print(
        json.dumps(
            {"stage": stage, "pack": pack, "audit": audit}[command](**args), indent=2
        )
    )
