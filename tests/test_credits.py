import json
from pathlib import Path
import shutil
import tempfile
import unittest
import wave
from audio_director.credits import Ledger, credit_units, provider_credit_units, fingerprint, requests_from_plan

ROOT = Path(__file__).resolve().parents[1]


class CreditsTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.plan = json.loads((ROOT / "examples/plan.json").read_text(encoding="utf-8"))
        self.requests = requests_from_plan(self.plan)
        self.request = self.requests["intro"]

    def test_request_stability_and_voice(self):
        key, _ = fingerprint(self.request)
        self.assertEqual(key, fingerprint(dict(reversed(list(self.request.items()))))[0])
        self.assertEqual(self.request["generations_count"], 1)
        self.plan["voices"]["narrator"] = "different"
        self.assertNotEqual(key, fingerprint(requests_from_plan(self.plan)["intro"])[0])

    def test_exact_credit_arithmetic(self):
        self.assertEqual(credit_units("0.125"), 125)
        for value in ("nan", "inf", "-1", "1.0001", "not a number"):
            with self.assertRaises(ValueError):
                credit_units(value)

    def test_provider_precision_rounds_up(self):
        for value, units in [(0.30000000000000004, 301), ("1.0001", 1001),
                             ("0.0000000000001", 1), ("3.125", 3125),
                             ("0", 0), ("6.000000000000000000000001", 6001)]:
            self.assertEqual(provider_credit_units(value), units)
        for value in ("nan", "inf", "-0.00001", True, None, "invalid"):
            with self.assertRaises(ValueError):
                provider_credit_units(value)

    def test_fractional_quote_does_not_exceed_budget(self):
        with Ledger(self.root, "1.001") as ledger:
            r = ledger.reserve(self.request, "1.0000000000000002")
            self.assertEqual(r["estimate_milli"], 1001)
            with self.assertRaisesRegex(ValueError, "budget exceeded"):
                ledger.reserve(self.requests["rain"], "0.00001")

    def test_reserved_budget_survives_restart(self):
        with Ledger(self.root, 50) as ledger:
            ledger.reserve(self.request, "20.5")
            self.assertEqual(ledger.status()["available_milli"], 29500)
        with Ledger(self.root) as ledger:
            with self.assertRaisesRegex(ValueError, "pending"):
                ledger.reserve(self.request, "1")
            with self.assertRaisesRegex(ValueError, "budget exceeded"):
                ledger.reserve(self.requests["rain"], 30)

    def test_two_connections_share_budget(self):
        with Ledger(self.root, 50) as first, Ledger(self.root) as second:
            first.reserve(self.request, 30)
            with self.assertRaisesRegex(ValueError, "budget exceeded"):
                second.reserve(self.requests["rain"], 21)

    def test_budget_not_silently_reset(self):
        with Ledger(self.root, 50):
            pass
        with self.assertRaisesRegex(ValueError, "fixed"):
            Ledger(self.root, 100)

    @unittest.skipUnless(shutil.which("ffprobe"), "FFprobe required")
    def test_cache_settlement_and_corruption(self):
        wav = self.root / "source.wav"
        with wave.open(str(wav), "wb") as w:
            w.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            w.writeframes(bytes(16000))
        with Ledger(self.root / "cache", 50) as ledger:
            reservation = ledger.reserve(self.request, 25)
            final = ledger.complete(reservation["key"], wav, 20, "provider-test-id")
            self.assertEqual(final["spent_milli"], 20000)
            self.assertEqual(final["available_milli"], 30000)
            repeat = ledger.reserve(self.request, 25)
            self.assertEqual(repeat["state"], "cached")
            manifest = ledger.manifest({"new_alias": self.request})
            self.assertEqual(manifest["new_alias"], repeat["path"])
            Path(repeat["path"]).write_bytes(b"corrupt")
            with self.assertRaisesRegex(ValueError, "corrupted"):
                ledger.reserve(self.request, 25)

    @unittest.skipUnless(shutil.which("ffprobe"), "FFprobe required")
    def test_overcharge_recorded_and_blocks_new_reservations(self):
        wav = self.root / "source.wav"
        with wave.open(str(wav), "wb") as w:
            w.setparams((1, 2, 8000, 0, "NONE", "not compressed"))
            w.writeframes(bytes(16000))
        with Ledger(self.root / "cache", 10) as ledger:
            reservation = ledger.reserve(self.request, 9)
            final = ledger.complete(reservation["key"], wav, 11, "provider-test-id")
            self.assertTrue(final["over_estimate"])
            self.assertEqual(final["available_milli"], -1000)
            with self.assertRaisesRegex(ValueError, "budget exceeded"):
                ledger.reserve(self.requests["rain"], 0)


if __name__ == "__main__":
    unittest.main()
