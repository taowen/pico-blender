"""Timeline marker rules shared by Blender and the desktop verifier."""

import re


def timeline(source):
    start, end = source["frames"]
    clips, cues = [], []
    for frame, label in source["markers"]:
        kind, name = label.split(":", 1)
        if not start <= frame <= end or not re.fullmatch("[A-Za-z][A-Za-z0-9_]*", name):
            raise ValueError(f"Invalid marker {label} at {frame}")
        if kind == "clip":
            if any(c["name"] == name or c["first"] == frame for c in clips):
                raise ValueError(f"Duplicate clip name or frame at {label}")
            clips.append({"name": name, "first": frame})
        elif kind == "cue":
            cues.append({"name": name, "frame": frame})
    if not clips:
        clips.append({"name": "full", "first": start})
    if clips[0]["first"] != start:
        raise ValueError("First clip must start on the first frame")
    for i, clip in enumerate(clips):
        clip["last"] = clips[i + 1]["first"] if i + 1 < len(clips) else end
        if clip["last"] <= clip["first"]:
            raise ValueError("Zero length clip")
    return clips, cues


def select(source, name):
    clips, cues = timeline(source)
    clip = next((c for c in clips if c["name"] == name), None)
    if not clip:
        raise ValueError(
            f"Unknown clip {name}. Available: {[c['name'] for c in clips]}"
        )
    a, b = clip["first"], clip["last"]
    markers = [(a, "clip:" + name)]
    for cue in cues:
        f = cue["frame"]
        if a <= f < b or f == b == source["frames"][1]:
            markers.append((f, "cue:" + cue["name"]))
    return a, b, markers
