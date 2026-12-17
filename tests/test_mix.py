import json
import math
from pathlib import Path
import shutil
import struct
import subprocess
import tempfile
import unittest
import wave
from audio_director.mix import build_mix, load_assets, render
from audio_director.probe import measure


def tone(path, seconds, hz, amplitude=10000):
    with wave.open(str(path), "wb") as w:
        w.setparams((1, 2, 48000, 0, "NONE", "not compressed"))
        raw = bytearray()
        for i in range(round(48000 * seconds)):
            raw += struct.pack("<h", round(amplitude * math.sin(2 * math.pi * hz * i / 48000)))
        w.writeframes(raw)


def event(id, asset, kind, start, end, gain=0, pan=0, loop=False):
    return dict(id=id, asset=asset, kind=kind, start_ms=start, end_ms=end,
                gain_db=gain, pan=pan, loop=loop)


@unittest.skipUnless(shutil.which("ffmpeg") and shutil.which("ffprobe"), "FFmpeg required")
class MixTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        tone(self.root / "voice.wav", 0.4, 440)
        tone(self.root / "bed.wav", 0.2, 220)
        self.assets = {"voice": self.root / "voice.wav", "bed": self.root / "bed.wav"}
        self.timeline = {"version": "1.0", "duration_ms": 1500,
                         "events": [event("v", "voice", "speech", 500, 900),
                                    event("b", "bed", "ambience", 0, 1300, -12, loop=True)]}

    def pcm(self, p):
        data = subprocess.check_output(["ffmpeg", "-v", "error", "-i", str(p),
                                        "-f", "s16le", "-acodec", "pcm_s16le", "-"])
        return list(struct.iter_unpack("<hh", data))

    def test_measure_relative_paths(self):
        manifest = self.root / "assets.json"
        manifest.write_text(json.dumps({"voice": "voice.wav", "bed": "bed.wav"}))
        self.assertAlmostEqual(measure(load_assets(manifest))["voice"], 0.4, places=3)

    def test_render_wav_and_mp3(self):
        wav = render(self.timeline, self.assets, self.root / "out.wav")
        mp3 = render(self.timeline, self.assets, self.root / "out.mp3")
        pcm = self.pcm(wav)
        self.assertEqual(len(pcm), 72000)
        self.assertGreater(max(abs(i[0]) for i in pcm[15000:20000]), 100)
        self.assertGreater(max(abs(i[0]) for i in pcm[25000:30000]), 1000)
        self.assertLess(max(abs(i[0]) for i in pcm[68000:]), 3)
        self.assertAlmostEqual(measure({"out": mp3})["out"], 1.5, delta=0.1)
        with self.assertRaisesRegex(ValueError, "already exists"):
            render(self.timeline, self.assets, wav)

    def test_pan_and_sync(self):
        self.timeline["events"] = [event("v", "voice", "speech", 500, 900, pan=-1)]
        pcm = self.pcm(render(self.timeline, self.assets, self.root / "left.wav"))
        self.assertLess(max(abs(x[0]) for x in pcm[:23000]), 3)
        self.assertGreater(max(abs(x[0]) for x in pcm[26000:30000]), 1000)
        self.assertLess(max(abs(x[1]) for x in pcm), 3)

    def test_ducking_reduces_bed_during_speech(self):
        self.timeline["events"][1]["gain_db"] = -6
        with_duck = self.pcm(render(self.timeline, self.assets, self.root / "duck.wav"))
        without = self.pcm(render(self.timeline, self.assets, self.root / "flat.wav", duck=False))
        # Measure the 220 Hz bed independently of the 440 Hz voice.
        def component(samples, start, end):
            return abs(sum(samples[i][0] * math.sin(2 * math.pi * 220 * i / 48000)
                           for i in range(start, end))) / (end - start)
        self.assertLess(component(with_duck, 32000, 41600),
                        component(without, 32000, 41600) * 0.8)
        self.assertAlmostEqual(component(with_duck, 9600, 19200),
                               component(without, 9600, 19200), delta=20)

    def test_peak_limiter(self):
        self.timeline["events"] = [event("v", "voice", "speech", 0, 400, gain=12),
                                   event("v2", "voice", "speech", 0, 400, gain=12)]
        pcm = self.pcm(render(self.timeline, self.assets, self.root / "limited.wav"))
        peak = max(abs(x) for pair in pcm for x in pair)
        self.assertGreater(peak, 20000)
        self.assertLessEqual(peak, 29300)

    def test_invalid_asset(self):
        with self.assertRaisesRegex(ValueError, "Missing asset"):
            build_mix(self.timeline, {})

    def test_silence(self):
        self.timeline["events"] = []
        pcm = self.pcm(render(self.timeline, self.assets, self.root / "silent.wav"))
        self.assertEqual(len(pcm), 72000)
        self.assertLess(max(abs(x[0]) for x in pcm), 3)


if __name__ == "__main__":
    unittest.main()
