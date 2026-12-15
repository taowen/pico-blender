"""Compare one PortalProbe run with the route clock. This is not a display FPS test."""

import argparse
import json
import math
import re
from pathlib import Path


def analyze(route, lines):
    first = route["firstFrame"]
    fps = route["fps"]
    count = len(route["poses"]) - 1
    duration = count / fps
    choices = {}
    warnings = []
    times = []
    peak = 0.0
    loops = {}
    states = route["check"]["states"]
    for line in lines:
        if "Portal probe failed" in line:
            raise ValueError("Runtime reported failure")
        match = re.search(r"skin=(.+?) resources=\[(.*?)\] index=(\d+)", line)
        if match:
            name, resources, index = match.groups()
            names = resources.split(", ") if resources else []
            index = int(index)
            if name in choices or index >= len(names):
                raise ValueError("Duplicate run, ambiguous mesh or missing track")
            if len(set(names)) != len(names):
                warnings.append(
                    f"{name}: duplicate clip names, isolate tracks visually"
                )
            choices[name] = index
            continue
        match = re.search(r"frame=(\d+) time=(\S+) skew=(\S+)", line)
        if not match:
            continue
        frame = int(match[1])
        time, skew = map(float, match.groups()[1:])
        if (
            not math.isfinite(time + skew)
            or skew < 0
            or time < 0
            or (times and time < times[-1])
        ):
            raise ValueError("Invalid clock or mixed runs")
        if not first <= frame <= first + count:
            raise ValueError("Frame outside route")
        error = abs((time * fps - (frame - first) + count / 2) % count - count / 2)
        if error > 1.001:
            raise ValueError(f"Frame {frame} inconsistent with {time} seconds")
        loop = round((time * fps - (frame - first)) / count)
        times.append(time)
        peak = max(peak, skew)
        phase = max(i for i, s in enumerate(states) if s["frame"] <= frame)
        loops.setdefault(loop, set()).add(phase)
    if not choices or len(times) < 2 or times[-1] <= times[0]:
        raise ValueError("No complete track list or advancing clock")
    if route.get("tracks") is not None and choices != route["tracks"]:
        raise ValueError("Controller selection differs from route")
    if peak * fps > 1:
        warnings.append("Sampled controller skew exceeds one authored frame")
    return {
        "selected": choices,
        "samples": len(times),
        "seconds": [times[0], times[-1]],
        "cycleSeconds": duration,
        "maxControllerSkewSeconds": peak,
        "cyclesSamplingEveryPlannedPhase": [
            i for i, row in loops.items() if len(row) == len(states)
        ],
        "warnings": warnings,
    }


if __name__ == "__main__":
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("route", type=Path)
    cli.add_argument("log", type=Path)
    args = cli.parse_args()
    with args.log.open(encoding="utf-8-sig") as stream:
        result = analyze(json.loads(args.route.read_text(encoding="utf-8-sig")), stream)
    print(json.dumps(result, indent=2))
