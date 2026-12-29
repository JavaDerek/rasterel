import os
from pathlib import Path
import subprocess as sp
import tempfile
import unittest
from unittest.mock import patch

from rasterel.charts import generate, measure
from rasterel.config import settings
from rasterel.media import probe
from rasterel.pipeline import render


class Render(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        cls.src = cls.root / "chart.mkv"
        generate(cls.src)
        cls.cfg = settings(overrides=["codec=ffv1", "hardware=false"])

    def test_fields_and_audio(self):
        dest = self.root / "fields.mkv"
        render(self.src, dest, self.cfg | {"interlaced": True})
        v, a, _ = probe(dest, True)
        self.assertEqual(v["nb_read_packets"], "50")
        flags = sp.check_output(
            [
                "ffprobe",
                "-v",
                "error",
                "-select_streams",
                "v",
                "-show_entries",
                "frame=interlaced_frame,top_field_first",
                "-of",
                "csv=p=0",
                str(dest),
            ],
            text=True,
        )
        self.assertEqual(flags.splitlines(), ["1,1"] * 50)
        self.assertEqual(a[0]["codec_name"], "pcm_s16le")
        result = measure(dest)
        self.assertEqual(result["field_instants"], 100)
        self.assertGreaterEqual(result["advancing_steps"], 97)
        self.assertLess(abs(result["audio_error_ms"]), 1)
        self.assertGreater(result["white_cut_levels"][2], 50)
        self.assertLess(result["white_cut_levels"][-1], 10)
        self.assertGreater(result["tail_above_10_codes_ms"], 0)
        self.assertLess(result["blue_minus_luma"]["relative_amplitude"][4], 0.4)
        self.assertGreater(result["luma"]["relative_amplitude"][4], 0.7)

    def test_switch_and_repeat(self):
        def digest(path):
            return sp.check_output(
                [
                    "ffmpeg",
                    "-v",
                    "error",
                    "-i",
                    str(path),
                    "-map",
                    "0:v",
                    "-f",
                    "hash",
                    "-",
                ]
            )

        dest = self.root / "switched.mkv"
        repeat = self.root / "repeat.mkv"
        for path in (dest, repeat):
            render(self.src, path, self.cfg, [1])
        self.assertEqual(digest(dest), digest(repeat))
        self.assertLess(measure(dest)["white_cut_levels"][1], 10)

    def test_no_clobber_or_partial_files(self):
        with self.assertRaises(FileExistsError):
            render(self.src, self.src, self.cfg)
        before = set(self.root.iterdir())
        with patch.dict(os.environ, RASTEREL_PAL="/bin/false"):
            with self.assertRaises((sp.CalledProcessError, OSError, RuntimeError)):
                render(self.src, self.root / "partial.mkv", self.cfg)
        self.assertEqual(before, set(self.root.iterdir()))

    def test_odd_duration_and_audio_offset(self):
        src = self.root / "offset.mp4"
        dst = self.root / "timed.mp4"
        sp.run(
            [
                "ffmpeg",
                "-v",
                "error",
                "-f",
                "lavfi",
                "-i",
                "testsrc2=r=50:s=320x180:d=1.02",
                "-itsoffset",
                "0.22",
                "-f",
                "lavfi",
                "-i",
                "anullsrc=cl=mono:r=48000:d=0.7",
                "-c:a",
                "aac",
                "-c:v",
                "libx264",
                str(src),
            ],
            check=True,
        )
        render(src, dst, self.cfg | {"codec": "h264"})
        v, a, _ = probe(dst)
        self.assertEqual(v["nb_frames"], "51")
        self.assertAlmostEqual(
            float(a[0]["start_time"]), float(probe(src)[1][0]["start_time"]), places=3
        )

    def test_early_eof(self):
        partial = self.root / "truncated.mkv"
        dest = self.root / "incomplete.mkv"
        with self.src.open("rb") as video:
            partial.write_bytes(video.read(self.src.stat().st_size // 2))
        with self.assertRaises((RuntimeError, sp.CalledProcessError)):
            render(partial, dest, settings("bypass", overrides=["codec=ffv1"]))
        self.assertFalse(dest.exists())

    def test_unknown_parameter(self):
        with self.assertRaises(ValueError):
            settings(overrides=["senstivity=0.3"])


if __name__ == "__main__":
    unittest.main()
