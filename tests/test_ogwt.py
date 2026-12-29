"""Check actual PAL field units, delivered line detail and tube exposure."""

import io
import subprocess as sp
import tempfile
import unittest
from pathlib import Path

import numpy as np

from rasterel import media
from rasterel.config import settings
from rasterel.pipeline import fields, render


class StudioMaster(unittest.TestCase):
    def test_vertical_impulse_in_pal_worker(self):
        pixels = np.zeros((288, 924, 4), np.uint8)
        pixels[:, :, 3] = 255
        pixels[96, :, :3] = 255
        pixels[140:220, :, :3] = 255
        pixels[181, :, :3] = 0
        for name, mix, expected in [
            ("ogwt1974", 0, 64),
            ("ogwt1974-master", 0, 0),
            ("ogwt1974-master", 0.5, 32),
            ("ogwt1974-sharper", 0, 0),
        ]:
            cfg = settings(name) | {"comb_mix": mix}
            pal = list(media.studio(cfg))[-1]
            raw = sp.check_output(pal, input=pixels.tobytes())
            rgb = np.frombuffer(raw, np.uint8).reshape(pixels.shape)
            profile = rgb[:, 100:-100, :3].mean((1, 2))
            # Two rows in one 288-line field become four in the output.
            for side in (-2, 2):
                self.assertAlmostEqual(profile[96 + side], expected, delta=2)
                self.assertAlmostEqual(255 - profile[181 + side], expected, delta=2)

    def test_split_retains_comb_colour(self):
        # Keep the signal away from clipping so RGB channel differences
        # reflect the decoded colour independently of changes in luma.
        pixels = np.full((288, 924, 4), [120, 104, 144, 255], np.uint8)
        pixels[::8, :, :3] += 50
        pixels[:, 460:, :3] = pixels[:, 460:, [2, 0, 1]]

        def decode(name, mix=0.0):
            cfg = settings(name) | {"comb_mix": mix}
            raw = sp.check_output(list(media.studio(cfg))[-1], input=pixels.tobytes())
            return np.frombuffer(raw, np.uint8).reshape(pixels.shape)[:, 60:-60, :3]

        comb = decode("ogwt1974")
        master = decode("ogwt1974-master")
        np.testing.assert_array_equal(decode("ogwt1974-master", 1.0), comb)
        change = master.astype(int) - comb
        self.assertGreater(np.abs(change).max(), 15)
        self.assertLessEqual(np.ptp(change, axis=2).max(), 2)

    def test_delivery_preserves_stationary_detail(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "source.mkv"
            dst = Path(folder) / "result.mkv"
            image = np.full((576, 768, 3), 100, np.uint8)
            image[224, :360] = 175
            image[:, 400:] = np.round(100 + 32 * np.cos(np.arange(576) * np.pi / 4))[
                :, None, None
            ]
            sp.run(
                [
                    *media.FF,
                    "-f",
                    "rawvideo",
                    "-s",
                    "768x576",
                    "-pix_fmt",
                    "rgb24",
                    "-r",
                    "50",
                    "-i",
                    "-",
                    "-c:v",
                    "ffv1",
                    src,
                ],
                input=image.tobytes() * 12,
                check=True,
            )
            render(
                src,
                dst,
                settings("ogwt1974-master") | {"hardware": False, "codec": "ffv1"},
            )
            raw = sp.check_output(
                [*media.FF, "-i", dst, "-pix_fmt", "gray", "-f", "rawvideo", "-"]
            )
            frames = np.frombuffer(raw, np.uint8).reshape(-1, 576, 768)
            for frame in frames[6:10]:
                y = frame[:, 50:300].mean(1)
                self.assertGreater(y[224] - y[196], 55)
                self.assertLess(max(y[220], y[228]) - y[196], 6)
                self.assertGreater(frame[40:-40, 470:680].mean(1).std(), 18)

    def test_shorter_integration_retains_overload(self):
        frame = np.full((576, 924, 4), 255, np.uint8)
        frame[:, :462, :3] = 110
        black = frame.copy()
        black[:, :, :3] = 0
        clip = frame.tobytes() * 16 + black.tobytes() * 8

        def readings(name):
            out = io.BytesIO()
            fields(io.BytesIO(clip), out, settings(name) | {"hardware": False}, set())
            return np.frombuffer(out.getvalue(), np.uint8).reshape(-1, 288, 924, 4)[
                :, 144, [200, 720], 1
            ]

        old = readings("ogwt1974")
        new = readings("ogwt1974-master")
        self.assertLess(abs(int(new[15, 0]) - int(old[15, 0])), 3)
        self.assertLess(new[16, 0], 0.7 * old[16, 0])
        self.assertEqual(new[17, 0], 0)
        self.assertGreater(new[18, 1], 50)
        self.assertEqual(new[-1, 1], 0)
