"""Render a measured timeline into a stereo WAV or MP3 without manual edits."""
import argparse
import json
import math
from pathlib import Path
import shutil
import subprocess
import tempfile

RATE = 48000


def _integer(value, name):
    if type(value) is not int or value < 0:
        raise ValueError(f"{name} must be a nonnegative integer")
    return value


def _num(value, lo, hi, name):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"Invalid {name}")
    if not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"Invalid {name}")
    return value


def _seconds(ms):
    return f"{ms / 1000:.3f}"


def build_mix(timeline, assets, *, duck=True):
    """Return FFmpeg input arguments and a filter graph; never execute a shell."""
    if not isinstance(timeline, dict) or timeline.get("version") != "1.0":
        raise ValueError("Unsupported timeline")
    total = _integer(timeline.get("duration_ms"), "duration")
    if not 0 < total <= 86400000:
        raise ValueError("Timeline duration outside supported range")
    if not isinstance(assets, dict) or not isinstance(timeline.get("events"), list):
        raise ValueError("Invalid asset manifest or events")
    inputs, filters, voices, beds = [], [], [], []
    used = set()
    for i, event in enumerate(timeline["events"]):
        if not isinstance(event, dict):
            raise ValueError("Invalid event")
        event_id = event.get("id")
        if not isinstance(event_id, str) or not event_id or event_id in used:
            raise ValueError("Invalid or duplicate event ID")
        used.add(event_id)
        asset = event.get("asset")
        if not isinstance(asset, str) or asset not in assets:
            raise ValueError(f"Missing asset for {event_id}")
        path = Path(assets[asset]).resolve()
        if not path.is_file():
            raise ValueError(f"Missing audio file: {path}")
        start = _integer(event.get("start_ms"), "start")
        end = _integer(event.get("end_ms"), "end")
        if not start < end <= total:
            raise ValueError(f"Invalid event range: {event_id}")
        kind = event.get("kind")
        if kind not in ("speech", "sfx", "ambience", "music"):
            raise ValueError("Invalid event kind")
        loop = event.get("loop", False)
        if not isinstance(loop, bool) or (loop and kind not in ("ambience", "music")):
            raise ValueError("Invalid loop")
        gain = _num(event.get("gain_db"), -60, 12, "gain")
        pan = _num(event.get("pan"), -1, 1, "pan")
        length = end - start
        # Stereo balance preserves the original two-channel image at center.
        left = 1 - max(0, pan)
        right = 1 + min(0, pan)
        if loop:
            inputs += ["-stream_loop", "-1"]
        inputs += ["-t", _seconds(length), "-i", str(path)]
        label = f"e{i}"
        chain = (
            f"[{i}:a]aresample={RATE},aformat=sample_fmts=fltp:channel_layouts=stereo,"
            f"asetpts=PTS-STARTPTS,atrim=duration={_seconds(length)},"
            f"apad=whole_dur={_seconds(length)},atrim=duration={_seconds(length)},"
            f"volume={gain}dB,pan=stereo|c0={left:.6f}*c0|c1={right:.6f}*c1"
        )
        effect = event.get("effect")
        if effect not in (None, "radio", "pa", "room") or (effect and kind != "speech"):
            raise ValueError("Invalid voice effect")
        if effect == "radio":
            chain += ",highpass=f=320,lowpass=f=3200,acompressor=threshold=0.1:ratio=4"
        elif effect == "pa":
            chain += ",highpass=f=180,lowpass=f=4200,aecho=0.8:0.9:55:0.22"
        elif effect == "room":
            chain += ",aecho=0.9:0.9:35:0.18"
        if effect:
            chain += f",atrim=duration={_seconds(length)}"
        if kind in ("music", "ambience") and length >= 100:
            # Small fades avoid clicks at cue edges; no fade inside a loop.
            chain += f",afade=t=in:d=0.040,afade=t=out:st={_seconds(length-40)}:d=0.040"
        filters.append(chain + f",adelay={start}:all=1[{label}]")
        (voices if kind == "speech" else beds).append(f"[{label}]")

    def bus(labels, name):
        if not labels:
            return False
        prefix = "".join(labels)
        if len(labels) > 1:
            prefix += f"amix=inputs={len(labels)}:duration=longest:normalize=0,"
        filters.append(prefix + f"apad=whole_dur={_seconds(total)},"
                       f"atrim=duration={_seconds(total)}[{name}]")
        return True

    has_voice = bus(voices, "voice")
    has_bed = bus(beds, "bed")
    if has_voice and has_bed:
        if duck:
            filters += ["[voice]asplit=2[voice_mix][key]",
                        "[bed][key]sidechaincompress=threshold=0.035:ratio=6:attack=20:release=250[docked]",
                        "[voice_mix][docked]amix=inputs=2:normalize=0:duration=first[sum]"]
        else:
            filters.append("[voice][bed]amix=inputs=2:normalize=0:duration=first[sum]")
        source = "[sum]"
    elif has_voice or has_bed:
        source = "[voice]" if has_voice else "[bed]"
    else:
        filters.append(f"anullsrc=r={RATE}:cl=stereo,atrim=duration={_seconds(total)}[silent]")
        source = "[silent]"
    # Disable automatic makeup gain. Compensate lookahead delay.
    filters.append(source + "alimiter=limit=0.891:level=0:latency=1,"
                   f"apad=whole_dur={_seconds(total)},atrim=duration={_seconds(total)}[out]")
    return inputs, ";\n".join(filters)


def render(timeline, assets, output, *, ffmpeg="ffmpeg", duck=True, overwrite=False):
    """Render into a temporary file and publish only after FFmpeg succeeds."""
    output = Path(output).resolve()
    suffix = output.suffix.lower()
    if suffix not in (".wav", ".mp3"):
        raise ValueError("Output must be WAV or MP3")
    if output.exists() and not overwrite:
        raise ValueError(f"Output already exists: {output}")
    if any(output == Path(path).resolve() for path in assets.values()):
        raise ValueError("Output must not replace an input asset")
    if not shutil.which(ffmpeg):
        raise ValueError("FFmpeg not found; install FFmpeg or specify --ffmpeg")
    inputs, graph = build_mix(timeline, assets, duck=duck)
    output.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="audio-director-", dir=output.parent) as tmp:
        rendered = Path(tmp) / ("render" + suffix)
        codec = ["-c:a", "pcm_s24le"] if suffix == ".wav" else ["-c:a", "libmp3lame", "-b:a", "192k"]
        args = [ffmpeg, "-nostdin", "-hide_banner", "-loglevel", "error", "-y",
                *inputs, "-filter_complex", graph, "-map", "[out]",
                "-ar", str(RATE), "-ac", "2", *codec, str(rendered)]
        if len(subprocess.list2cmdline(args)) > 30000:
            raise ValueError("Too many inputs for one render; split into shorter scenes or chapters")
        try:
            subprocess.run(args, check=True, capture_output=True, text=True)
        except subprocess.CalledProcessError as exc:
            raise ValueError(f"FFmpeg render failed (exit {exc.returncode}): {exc.stderr}") from exc
        if not rendered.is_file() or rendered.stat().st_size == 0:
            raise ValueError("FFmpeg did not create an audio file")
        if output.exists() and not overwrite:
            raise ValueError(f"Output already exists: {output}")
        rendered.replace(output)
    return output


def load_assets(path):
    path = Path(path).resolve()
    content = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(content, dict) or any(not isinstance(p, str) or not p for p in content.values()):
        raise ValueError("Asset manifest must map IDs to audio paths")
    return {key: (path.parent / value).resolve() for key, value in content.items()}


def main():
    parser = argparse.ArgumentParser(description="Render an audio drama timeline")
    parser.add_argument("timeline", type=Path)
    parser.add_argument("assets", type=Path)
    parser.add_argument("output", type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--no-duck", action="store_true")
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    try:
        timeline = json.loads(args.timeline.read_text(encoding="utf-8-sig"))
        render(timeline, load_assets(args.assets), args.output, ffmpeg=args.ffmpeg,
               duck=not args.no_duck, overwrite=args.overwrite)
    except subprocess.CalledProcessError as exc:
        parser.exit(1, f"FFmpeg failed: {exc.stderr}\n")
    except (ValueError, OSError) as exc:
        parser.exit(1, f"Render failed: {exc}\n")


if __name__ == "__main__":
    main()
