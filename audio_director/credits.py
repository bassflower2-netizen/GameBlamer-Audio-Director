"""Persistent fail-closed credit reservation and content-addressed asset cache.

No network calls. The caller must reserve a quote before invoking a paid tool.
An interrupted reservation remains pending and is never automatically retried.
"""
import argparse
from contextlib import contextmanager
from decimal import Decimal, InvalidOperation, ROUND_CEILING
import hashlib
import json
from pathlib import Path
import shutil
import sqlite3
import subprocess
import tempfile
from .probe import measure

PROVIDER = "elevencreative-mcp"
MODELS = {"speech": ("tts", "eleven_v3"), "sfx": ("sfx", "eleven_text_to_sound_v2"),
          "ambience": ("sfx", "eleven_text_to_sound_v2"), "music": ("music", "eleven_music_v1")}


def credit_units(value):
    """Integer milli-credits; no binary floating point in budget arithmetic."""
    try:
        d = Decimal(str(value))
        units = d * 1000
        if not d.is_finite() or not 0 <= d <= 1000000000 or units != units.to_integral_value():
            raise ValueError("Credits must be nonnegative with at most three decimal places")
        return int(units)
    except InvalidOperation as exc:
        raise ValueError("Invalid credit amount") from exc


def provider_credit_units(value):
    """Round positive provider amounts UP to one milli-credit.

    ElevenCreative can report decimal amounts beyond three places (including
    floating-point artifacts). Never round a reservation or settlement down.
    The user-entered budget still uses the strict credit_units function.
    """
    try:
        d = Decimal(str(value))
        if not d.is_finite() or not 0 <= d <= 1000000000:
            raise ValueError("Provider credits must be finite and nonnegative")
        return int(d.quantize(Decimal("0.001"), rounding=ROUND_CEILING) * 1000)
    except InvalidOperation as exc:
        raise ValueError("Invalid provider credit amount") from exc


def requests_from_plan(plan):
    if not isinstance(plan, dict) or plan.get("version") != "1.0":
        raise ValueError("Unsupported production plan")
    requests = {}
    for asset_id, asset in plan["assets"].items():
        if not isinstance(asset, dict) or asset.get("kind") not in MODELS:
            raise ValueError(f"Invalid asset: {asset_id}")
        node, default_model = MODELS[asset["kind"]]
        prompt = asset.get("prompt")
        if not isinstance(prompt, str) or not prompt.strip():
            raise ValueError(f"Missing prompt for {asset_id}")
        # Keep model and settings in the fingerprint. No silently changed defaults.
        request = {"provider": PROVIDER, "node_type": node,
                   "model_id": asset.get("model_id", default_model), "prompt": prompt,
                   "generations_count": 1}
        if not isinstance(request["model_id"], str) or not request["model_id"].strip():
            raise ValueError(f"Invalid model for {asset_id}")
        if node == "tts":
            voice = plan["voices"].get(asset.get("speaker"))
            if not isinstance(voice, str) or not voice.strip():
                raise ValueError(f"Unknown voice for {asset_id}")
            request["voice_id"] = voice
        requests[asset_id] = request
    return requests


def fingerprint(request):
    data = json.dumps(request, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
    return hashlib.sha256(data.encode("utf-8")).hexdigest(), data


def file_hash(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


class Ledger:
    def __init__(self, root, budget=None):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)
        self.db = sqlite3.connect(self.root / "ledger.sqlite3", timeout=30, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS settings (id INTEGER PRIMARY KEY CHECK(id=1), budget INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS assets (
            key TEXT PRIMARY KEY, request TEXT NOT NULL, state TEXT NOT NULL,
            estimate INTEGER NOT NULL, actual INTEGER, file TEXT, sha TEXT, receipt TEXT);
        """)
        try:
            with self.transaction():
                row = self.db.execute("SELECT budget FROM settings WHERE id=1").fetchone()
                if row is None:
                    if budget is None:
                        raise ValueError("Initialize ledger with a credit budget")
                    self.db.execute("INSERT INTO settings VALUES (1, ?)", (credit_units(budget),))
                elif budget is not None and row["budget"] != credit_units(budget):
                    raise ValueError("Budget is fixed for this ledger; reuse the original budget")
        except BaseException:
            self.db.close()
            raise

    def close(self):
        self.db.close()

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        else:
            self.db.execute("COMMIT")

    def _row(self, key):
        return self.db.execute("SELECT * FROM assets WHERE key=?", (key,)).fetchone()

    def status(self):
        budget = self.db.execute("SELECT budget FROM settings WHERE id=1").fetchone()[0]
        spent, pending = self.db.execute("""
            SELECT COALESCE(SUM(actual),0),
                   COALESCE(SUM(CASE WHEN state='pending' THEN estimate ELSE 0 END),0)
            FROM assets
        """).fetchone()
        return dict(budget_milli=budget, spent_milli=spent, reserved_milli=pending,
                    available_milli=budget-spent-pending)

    def cached(self, row):
        if row["state"] != "complete":
            raise ValueError("Generation is pending; reconcile existing charge, never retry automatically")
        p = self.root / row["file"]
        if not p.is_file() or file_hash(p) != row["sha"]:
            raise ValueError("Cached audio missing or corrupted; recover original asset instead of regenerating")
        return p

    def reserve(self, request, estimate):
        units = provider_credit_units(estimate)
        key, canonical = fingerprint(request)
        with self.transaction():
            row = self._row(key)
            if row:
                return {"key": key, "state": "cached", "path": str(self.cached(row))}
            if units > self.status()["available_milli"]:
                raise ValueError("Credit budget exceeded")
            self.db.execute("INSERT INTO assets (key,request,state,estimate) VALUES (?,?,'pending',?)",
                            (key, canonical, units))
        return {"key": key, "state": "reserved", "estimate_milli": units}

    def lookup(self, request):
        key, _ = fingerprint(request)
        row = self._row(key)
        return key, dict(row) if row is not None else None

    def remember_run(self, key, receipt):
        """Persist provider run IDs before polling; never repeat a paid start."""
        encoded = json.dumps(receipt, sort_keys=True)
        with self.transaction():
            row = self._row(key)
            if row is None or row["state"] != "pending" or row["receipt"] is not None:
                raise ValueError("Cannot replace existing run receipt")
            self.db.execute("UPDATE assets SET receipt=? WHERE key=?", (encoded, key))

    def complete(self, key, source, actual, receipt, *, ffprobe="ffprobe"):
        """Import a previously generated file and settle with its reported actual charge."""
        units = provider_credit_units(actual)
        if not isinstance(receipt, str) or not receipt.strip():
            raise ValueError("Provider generation receipt required")
        source = Path(source).resolve()
        if source.suffix.lower() not in (".mp3", ".wav", ".flac", ".m4a", ".ogg"):
            raise ValueError("Unsupported audio extension")
        with self.transaction():
            row = self._row(key)
            if row is None or row["state"] != "pending":
                raise ValueError("No outstanding reservation")
            # Preserve the actual charge even if it exceeds the estimate.
            # A failed validation leaves the reservation pending, not available for automatic retries.
            target = self.root / (key + source.suffix.lower())
            with tempfile.TemporaryDirectory(dir=self.root) as tmp:
                staging = Path(tmp) / target.name
                shutil.copyfile(source, staging)
                measure({"returned_audio": staging}, ffprobe)
                digest = file_hash(staging)
                staging.replace(target)
            self.db.execute("UPDATE assets SET state='complete',actual=?,file=?,sha=?,receipt=? WHERE key=?",
                            (units, target.name, digest, receipt, key))
        return {"path": str(target), "over_estimate": units > row["estimate"], **self.status()}

    def manifest(self, requests):
        paths = {}
        for asset_id, request in requests.items():
            key, _ = fingerprint(request)
            row = self._row(key)
            if row is None:
                raise ValueError(f"No reservation for {asset_id}")
            paths[asset_id] = str(self.cached(row))
        return paths


def _read(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def main():
    parser = argparse.ArgumentParser(description="Manage local production requests and credit reservations")
    parser.add_argument("--root", type=Path, required=True)
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init")
    init.add_argument("budget")
    sub.add_parser("status")
    for command in ("requests", "manifest", "reserve"):
        p = sub.add_parser(command)
        p.add_argument("plan", type=Path)
        if command == "reserve":
            p.add_argument("asset")
            p.add_argument("estimate")
        if command == "manifest":
            p.add_argument("output", type=Path)
    p = sub.add_parser("complete")
    p.add_argument("key")
    p.add_argument("audio", type=Path)
    p.add_argument("actual")
    p.add_argument("receipt")
    args = parser.parse_args()
    try:
        if args.command == "requests":
            result = requests_from_plan(_read(args.plan))
        else:
            with Ledger(args.root, getattr(args, "budget", None)) as ledger:
                if args.command in ("init", "status"):
                    result = ledger.status()
                elif args.command == "reserve":
                    result = ledger.reserve(requests_from_plan(_read(args.plan))[args.asset], args.estimate)
                elif args.command == "complete":
                    result = ledger.complete(args.key, args.audio, args.actual, args.receipt)
                else:
                    result = ledger.manifest(requests_from_plan(_read(args.plan)))
                    args.output.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n",
                                           encoding="utf-8")
        print(json.dumps(result, indent=2, ensure_ascii=False))
    except (ValueError, KeyError, TypeError, OSError, sqlite3.Error, subprocess.CalledProcessError) as exc:
        parser.exit(1, f"Production stopped: {exc}\n")


if __name__ == "__main__":
    main()
