import copy
import json
from pathlib import Path
import unittest
from audio_director.timeline import compile_timeline

ROOT = Path(__file__).resolve().parents[1]


class TimelineTests(unittest.TestCase):
    def setUp(self):
        self.plan = json.loads((ROOT / "examples/plan.json").read_text(encoding="utf-8"))
        self.durations = json.loads((ROOT / "examples/durations.json").read_text(encoding="utf-8"))

    def compile(self):
        return compile_timeline(self.plan, self.durations)

    def test_timing(self):
        result = self.compile()
        self.assertEqual(result["duration_ms"], 9800)
        events = {event["id"]: event for event in result["events"]}
        self.assertEqual(events["station/line1"]["start_ms"], 2000)
        self.assertEqual(events["station/relay"]["start_ms"], 5200)
        self.assertEqual(events["station/line2"]["start_ms"], 6200)
        self.assertEqual(events["station/rainbed"]["end_ms"], 9800)
        self.assertTrue(events["station/rainbed"]["loop"])

    def test_adapts_to_actual_duration(self):
        self.durations["intro"] = 4.2
        events = {e["id"]: e for e in self.compile()["events"]}
        self.assertEqual(events["station/relay"]["start_ms"], 6200)
        self.assertEqual(events["station/line2"]["start_ms"], 7200)

    def test_missing_audio(self):
        del self.durations["rain"]
        with self.assertRaisesRegex(ValueError, "Missing measured duration"):
            self.compile()

    def test_unknown_anchor(self):
        self.plan["scenes"][0]["cues"][0]["anchor"] = "missing.start"
        with self.assertRaisesRegex(ValueError, "Unknown anchor"):
            self.compile()

    def test_outside_scene(self):
        self.plan["scenes"][0]["cues"][1]["offset_s"] = -10
        with self.assertRaisesRegex(ValueError, "Cue outside scene"):
            self.compile()

    def test_unknown_voice(self):
        self.plan["voices"].pop("guard")
        with self.assertRaisesRegex(ValueError, "Unknown speaker"):
            self.compile()

    def test_duplicate_event(self):
        self.plan["scenes"][0]["cues"].append(copy.deepcopy(self.plan["scenes"][0]["cues"][0]))
        with self.assertRaisesRegex(ValueError, "Duplicate event ID"):
            self.compile()

    def test_bad_number(self):
        self.durations["reply"] = float("nan")
        with self.assertRaises(ValueError):
            self.compile()


if __name__ == "__main__":
    unittest.main()
