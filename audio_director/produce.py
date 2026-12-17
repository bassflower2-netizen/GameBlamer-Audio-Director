"""End-to-end orchestration of a pre-authored chapter plan."""
import asyncio
import json
from pathlib import Path
import tempfile
from .credits import Ledger, requests_from_plan, fingerprint, provider_credit_units
from .probe import measure
from .timeline import compile_timeline
from .mix import render


def read_plan(path):
    plan = json.loads(Path(path).read_text(encoding="utf-8-sig"))
    # Catch wiring/anchor errors before spending. Durations are provisional for
    # semantic validation only; actual cue boundaries are computed after audio.
    requests = requests_from_plan(plan)
    for scene in plan["scenes"]:
        if not scene["lines"]:
            raise ValueError("A scene needs at least one dialogue/narration line")
        anchors = {"scene.start", "scene.end"}
        for line in scene["lines"]:
            if line["asset"] not in requests or requests[line["asset"]]["node_type"] != "tts":
                raise ValueError("Unknown speech asset")
            if f"{line['id']}.start" in anchors:
                raise ValueError("Duplicate/reserved line ID")
            anchors.update((f"{line['id']}.start", f"{line['id']}.end"))
        for cue in scene.get("cues", []):
            if cue["asset"] not in requests or requests[cue["asset"]]["node_type"] == "tts":
                raise ValueError("Unknown background asset")
            if cue["anchor"] not in anchors or cue.get("until", cue["anchor"]) not in anchors:
                raise ValueError("Unknown cue anchor")
    return plan


async def acquire(plan, ledger, provider, *, approve=lambda _: False, log=print, cancelled=lambda: False):
    requests = requests_from_plan(plan)
    unique = {fingerprint(req)[0]: req for req in requests.values()}
    names = {fingerprint(req)[0]: asset_id for asset_id, req in requests.items()}
    quotes = {}
    pending = {}
    for key, request in unique.items():
        if cancelled():
            raise InterruptedError("Cancelled")
        _, row = ledger.lookup(request)
        if row:
            if row["state"] == "complete":
                ledger.cached(row)
            elif row["receipt"]:
                pending[key] = json.loads(row["receipt"])
            else:
                raise ValueError("Unknown pending generation. Check ElevenLabs before continuing.")
            continue
        quotes[key] = await provider.quote(request)
        try:
            units = provider_credit_units(quotes[key]["credits"])
        except (ValueError, KeyError) as exc:
            raise ValueError(f"Ungültige Kostenschätzung für Asset {names[key]}: {exc}") from exc
        log(f"Kostenschätzung {len(quotes)}/{len(unique)} · {names[key]} · {units/1000:.3f} Credits")
    total = sum(provider_credit_units(q["credits"]) for q in quotes.values())
    if total > ledger.status()["available_milli"]:
        raise ValueError(f"Budget reicht nicht: benötigt {total/1000:.3f} neue Credits.")
    if total or quotes:
        if not approve(total / 1000):
            raise InterruptedError("Production not approved")
    for index, (key, request) in enumerate(unique.items(), 1):
        if cancelled():
            raise InterruptedError("Cancelled; saved assets remain in cache")
        if key in pending:
            receipt = pending[key]
        elif key in quotes:
            reservation = ledger.reserve(request, quotes[key]["credits"])
            if reservation["state"] == "cached":
                continue
            receipt = await provider.start(quotes[key])
            ledger.remember_run(key, receipt)
        else:
            continue
        result = await provider.finish(receipt)
        # FFprobe identifies the actual container regardless of filename suffix.
        # Convert to a canonical local WAV so the cached filename is accurate.
        with tempfile.TemporaryDirectory(dir=ledger.root) as tmp:
            raw = Path(tmp) / "download.bin"
            wav = Path(tmp) / "audio.wav"
            await provider.download(result, raw)
            import subprocess
            subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(raw),
                            "-map", "0:a:0", "-c:a", "pcm_s24le", str(wav)],
                           check=True, capture_output=True)
            settlement = ledger.complete(key, wav, result["credits"], result["generation_id"])
        log(f"Audio {index}/{len(unique)} · verbraucht {settlement['spent_milli']/1000:.3f} Credits")
        if settlement["available_milli"] < 0:
            raise ValueError("Provider exceeded approved budget. Further generation stopped.")
    return ledger.manifest(requests)


def render_plan(plan, assets, output, log=print):
    output = Path(output).resolve()
    output.mkdir(parents=True, exist_ok=True)
    durations = measure(assets)
    timeline = compile_timeline(plan, durations)
    (output / "timeline.json").write_text(json.dumps(timeline, ensure_ascii=False, indent=2), encoding="utf-8")
    (output / "asset_manifest.json").write_text(json.dumps(assets, ensure_ascii=False, indent=2), encoding="utf-8")
    log("Mische Sprache, Geräusche und Musik …")
    wav, mp3 = output / "chapter.wav", output / "chapter.mp3"
    # Render one scene at a time: bound FFmpeg argument lengths on Windows.
    import subprocess
    with tempfile.TemporaryDirectory(dir=output) as temp:
        temp = Path(temp)
        scenes = timeline["scenes"]
        for index, scene in enumerate(scenes):
            start, end = scene["start_ms"], scene["end_ms"]
            events = [dict(e, start_ms=e["start_ms"]-start, end_ms=e["end_ms"]-start)
                      for e in timeline["events"] if start <= e["start_ms"] < end]
            part = {"version": "1.0", "duration_ms": end-start, "events": events}
            render(part, assets, temp / f"part{index:05}.wav")
        concat = temp / "parts.txt"
        concat.write_text("".join(f"file 'part{i:05}.wav'\n" for i in range(len(scenes))), encoding="ascii")
        unmastered = temp / "unmastered.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-f", "concat",
                        "-safe", "1", "-i", str(concat), "-c:a", "pcm_s24le", str(unmastered)],
                       check=True, capture_output=True)
        # One chapter-wide normalization pass; preserve dynamics and apply peak protection.
        target = temp / "master.wav"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(unmastered),
                        "-af", "loudnorm=I=-16:TP=-1.5:LRA=11", "-ar", "48000",
                        "-ac", "2", "-c:a", "pcm_s24le", str(target)],
                       check=True, capture_output=True)
        target.replace(wav)
    # Encode MP3 from the same master, rather than doing the full mix twice.
    import subprocess
    with tempfile.TemporaryDirectory(dir=output) as temp:
        target = Path(temp) / "chapter.mp3"
        subprocess.run(["ffmpeg", "-nostdin", "-v", "error", "-y", "-i", str(wav),
                        "-c:a", "libmp3lame", "-b:a", "192k", str(target)],
                       check=True, capture_output=True)
        target.replace(mp3)
    log(f"Fertig: {timeline['duration_ms']/1000:.1f} Sekunden")
    return wav, mp3
