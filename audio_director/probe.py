"""Measure the selected audio streams for the timeline compiler."""
import argparse
import json
import math
from pathlib import Path
import subprocess
from .mix import load_assets


def measure(assets, ffprobe="ffprobe"):
    durations = {}
    for key, path in assets.items():
        result = subprocess.run(
            [ffprobe, "-v", "error", "-select_streams", "a:0", "-show_entries",
             "stream=duration:format=duration", "-of", "json", str(path)],
            check=True, capture_output=True, text=True)
        info = json.loads(result.stdout)
        streams = info.get("streams", [])
        if not streams:
            raise ValueError(f"No audio stream: {key}")
        value = streams[0].get("duration")
        if value in (None, "N/A"):
            value = info.get("format", {}).get("duration")
        try:
            duration = float(value)
        except (ValueError, TypeError):
            raise ValueError(f"Audio duration unavailable: {key}") from None
        if not math.isfinite(duration) or duration <= 0:
            raise ValueError(f"Invalid audio duration: {key}")
        durations[key] = duration
    return durations


def main():
    parser = argparse.ArgumentParser(description="Measure audio asset lengths")
    parser.add_argument("assets", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffprobe", default="ffprobe")
    args = parser.parse_args()
    try:
        durations = measure(load_assets(args.assets), args.ffprobe)
        args.output.write_text(json.dumps(durations, indent=2) + "\n", encoding="utf-8")
    except (ValueError, OSError, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Probe failed: {exc}\n")


if __name__ == "__main__":
    main()
