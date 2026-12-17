"""Compile an authored production plan into measured, deterministic audio cues."""
import math

KINDS = {"speech", "sfx", "ambience", "music"}


def _mapping(value, label):
    if not isinstance(value, dict):
        raise ValueError(f"{label} must be an object")
    return value


def _list(value, label):
    if not isinstance(value, list):
        raise ValueError(f"{label} must be an array")
    return value


def _id(value, label):
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _number(value, label, lo=0, hi=86400):
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise ValueError(f"{label} must be a number")
    if not math.isfinite(value) or not lo <= value <= hi:
        raise ValueError(f"{label} must be between {lo} and {hi}")
    return value


def _ms(value, label, lo=0, hi=86400):
    return round(_number(value, label, lo, hi) * 1000)


def compile_timeline(plan, durations):
    """Use actual measured asset durations (seconds), never word-count estimates."""
    plan = _mapping(plan, "plan")
    durations = _mapping(durations, "durations")
    if plan.get("version") != "1.0":
        raise ValueError("Unsupported production plan version")
    assets = _mapping(plan.get("assets"), "assets")
    voices = _mapping(plan.get("voices"), "voices")
    for actor, voice in voices.items():
        _id(actor, "actor")
        _id(voice, "voice mapping")
    lengths = {}
    for asset_id, asset in assets.items():
        _id(asset_id, "asset ID")
        asset = _mapping(asset, asset_id)
        if not isinstance(asset.get("kind"), str) or asset["kind"] not in KINDS:
            raise ValueError(f"Unknown kind: {asset_id}")
        _id(asset.get("prompt"), f"{asset_id} prompt")
        if asset["kind"] == "speech":
            if not isinstance(asset.get("speaker"), str) or asset["speaker"] not in voices:
                raise ValueError(f"Unknown speaker for {asset_id}")
        if asset_id not in durations:
            raise ValueError(f"Missing measured duration: {asset_id}")
        lengths[asset_id] = _ms(durations[asset_id], asset_id, 0.001)
    events = []
    scene_ranges = []
    used_ids = set()
    scene_ids = set()
    cursor = 0

    def add(event_id, asset_id, start, end, gain, pan, loop=False, effect=None):
        _id(event_id, "event ID")
        if event_id in used_ids:
            raise ValueError(f"Duplicate event ID: {event_id}")
        used_ids.add(event_id)
        if effect not in (None, "radio", "pa", "room"):
            raise ValueError(f"Unknown speech effect: {effect}")
        events.append({"id": event_id, "asset": asset_id,
                       "kind": assets[asset_id]["kind"],
                       "start_ms": start, "end_ms": end,
                       "gain_db": _number(gain, "gain_db", -60, 12),
                       "pan": _number(pan, "pan", -1, 1),
                       "loop": loop, "effect": effect})

    scenes = _list(plan.get("scenes"), "scenes")
    if not scenes:
        raise ValueError("No scenes")
    for scene in scenes:
        scene = _mapping(scene, "scene")
        scene_id = _id(scene.get("id"), "scene ID")
        if scene_id in scene_ids:
            raise ValueError(f"Duplicate scene ID: {scene_id}")
        scene_ids.add(scene_id)
        start = cursor
        anchors = {"scene.start": start}
        cursor += _ms(scene.get("lead_in_s", 0), "lead-in")
        for line in _list(scene.get("lines"), "lines"):
            line = _mapping(line, "line")
            line_id = _id(line.get("id"), "line ID")
            if line_id == "scene":
                raise ValueError("Reserved line ID: scene")
            asset_id = _id(line.get("asset"), "speech asset")
            if asset_id not in assets or assets[asset_id]["kind"] != "speech":
                raise ValueError(f"Not a speech asset: {asset_id}")
            cursor += _ms(line.get("pause_before_s", 0), "pause")
            end = cursor + lengths[asset_id]
            anchors[f"{line_id}.start"] = cursor
            anchors[f"{line_id}.end"] = end
            add(f"{scene_id}/{line_id}", asset_id, cursor, end,
                line.get("gain_db", 0), line.get("pan", 0), effect=line.get("effect"))
            cursor = end
        cursor += _ms(scene.get("tail_s", 0), "tail")
        if cursor <= start:
            raise ValueError(f"Scene has no duration: {scene_id}")
        anchors["scene.end"] = cursor
        for cue in _list(scene.get("cues", []), "cues"):
            cue = _mapping(cue, "cue")
            asset_id = _id(cue.get("asset"), "cue asset")
            if asset_id not in assets or assets[asset_id]["kind"] == "speech":
                raise ValueError(f"Not a background asset: {asset_id}")
            anchor = _id(cue.get("anchor"), "anchor")
            if anchor not in anchors:
                raise ValueError(f"Unknown anchor: {anchor}")
            at = anchors[anchor] + _ms(cue.get("offset_s", 0), "offset", -86400)
            loop = cue.get("loop", False)
            if not isinstance(loop, bool):
                raise ValueError("loop must be boolean")
            if loop and assets[asset_id]["kind"] not in ("ambience", "music"):
                raise ValueError("Only ambience and music can loop")
            until = cue.get("until")
            if until is not None and (not isinstance(until, str) or until not in anchors):
                raise ValueError(f"Unknown end anchor: {until}")
            end = anchors[until] if until is not None else at + lengths[asset_id]
            if not loop:
                end = min(end, at + lengths[asset_id])
            if not start <= at < end <= cursor:
                raise ValueError(f"Cue outside scene: {cue.get('id')}; adjust lead-in/tail or until")
            cue_id = _id(cue.get("id"), "cue ID")
            add(f"{scene_id}/{cue_id}", asset_id, at, end,
                cue.get("gain_db", -18), cue.get("pan", 0), loop)
        scene_ranges.append({"id": scene_id, "start_ms": start, "end_ms": cursor})
    return {"version": "1.0", "duration_ms": cursor, "scenes": scene_ranges,
            "events": sorted(events, key=lambda event: (event["start_ms"], event["id"]))}
