"""Studio colour, acquisition and optional pickup tests."""

from pathlib import Path
import subprocess as sp
import tempfile
import unittest

import numpy as np

from rasterel import media, response
from rasterel.config import settings
from rasterel.pipeline import render


class Studio(unittest.TestCase):
    def test_studio_colour_response(self):
        studio = settings("ogwt1974-studio")
        original = settings("ogwt1974-experimental")

        # The warm trim should favour a saturated midtone without
        # tinting neutral midtones or adding colour to deep shadows.
        def spread(rgb, config):
            return np.ptp(response.response(rgb, config))

        warm = (0.68, 0.32, 0.16)
        dark = (0.09, 0.05, 0.03)
        self.assertGreater(spread(warm, studio), spread(warm, original))
        self.assertLess(spread(dark, studio), spread(dark, original))
        np.testing.assert_allclose(response.response([0.4] * 3, studio), [0.4] * 3)
        ramp = np.array(
            [response.response([v] * 3, studio) for v in np.linspace(0, 1, 256)]
        )
        self.assertTrue(np.all(np.diff(ramp, axis=0) >= 0))
        self.assertTrue(np.all((0 <= ramp) & (ramp <= 1)))

    def test_studio_cut_clears_overload(self):
        # An overexposed lamp goes dark. Only the continuous shot
        # should carry charge into the next field.
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "lamp.mkv"
            frames = np.zeros((24, 96, 128), np.uint8)
            frames[:16, 16:80, 32:96] = 255
            sp.run(
                [
                    *media.FF,
                    "-f",
                    "rawvideo",
                    "-s",
                    "128x96",
                    "-r",
                    "50",
                    "-pix_fmt",
                    "gray",
                    "-i",
                    "-",
                    "-c:v",
                    "ffv1",
                    src,
                ],
                input=frames.tobytes(),
                check=True,
            )
            cfg = settings("ogwt1974-studio") | dict(
                hardware=False, cadence="50p", codec="ffv1"
            )
            for label, cuts in [("hold", []), ("switch", [16 / 50])]:
                dst = Path(folder) / f"{label}.mkv"
                self.assertEqual(render(src, dst, cfg, cuts=cuts), 24)
                data = sp.check_output(
                    [*media.FF, "-i", dst, "-pix_fmt", "gray", "-f", "rawvideo", "-"]
                )
                images = np.frombuffer(data, np.uint8).reshape(24, 576, 768)
                levels = images[:, 260:300:2, 350:410].mean(axis=(1, 2))
                self.assertGreater(levels[14], 225)
                if cuts:
                    self.assertLess(levels[16], 5)
                else:
                    self.assertGreater(levels[16], 50)
                self.assertLess(levels[-1], 5)

    def test_input_modes(self):
        cfg = settings("ogwt1974-studio")
        video = {
            "avg_frame_rate": "50/1",
            "r_frame_rate": "50/1",
            "field_order": "progressive",
            "duration": "1",
            "width": 768,
            "height": 576,
        }
        self.assertEqual(media.cadence(video, cfg | {"cadence": "mci"}), "fps=50")
        for mode in ("50i-tff", "50i-bff"):
            with self.assertRaises(ValueError):
                media.cadence(video, cfg | {"cadence": mode})
        with self.assertRaises(ValueError):
            media.cadence(video | {"avg_frame_rate": "24/1"}, cfg | {"cadence": "50p"})
        with self.assertRaises(ValueError):
            settings("bypass", overrides=["luma_pickup=1.0"])

    def test_field_order_and_count(self):
        with tempfile.TemporaryDirectory() as folder:
            for mode, fx in [
                ("50p", "null"),
                ("50i-tff", "tinterlace=interleave_top"),
                ("50i-bff", "tinterlace=interleave_bottom"),
            ]:
                src, dst = (Path(folder) / f"{mode}-{n}.mkv" for n in (0, 1))
                raw = np.zeros((24, 96, 128), np.uint8)
                for i, frame in enumerate(raw):
                    frame[:, 10 + 3 * i : 24 + 3 * i] = 190
                sp.run(
                    [
                        *media.FF,
                        "-f",
                        "rawvideo",
                        "-s",
                        "128x96",
                        "-pix_fmt",
                        "gray",
                        "-r",
                        "50",
                        "-i",
                        "-",
                        "-vf",
                        "format=yuv444p," + fx,
                        "-c:v",
                        "ffv1",
                        src,
                    ],
                    input=raw.tobytes(),
                    check=True,
                )
                cfg = settings("bypass") | dict(
                    cadence=mode, codec="ffv1", size="128x96"
                )
                self.assertEqual(render(src, dst, cfg), 24)
                data = sp.check_output(
                    [*media.FF, "-i", dst, "-pix_fmt", "gray", "-f", "rawvideo", "-"]
                )
                rows = np.frombuffer(data, np.uint8).reshape(24, 96, 128)
                # The physically scanned rows must come from the same instant.
                parity = 1 if mode == "50i-bff" else 0
                for i, image in enumerate(rows):
                    line = image[42 + ((i + parity) % 2)]
                    np.testing.assert_array_equal(line > 100, raw[i, 42] > 100)

    def test_independent_pickup(self):
        with tempfile.TemporaryDirectory() as folder:
            src = Path(folder) / "neutral.mkv"
            sp.run(
                [
                    *media.FF,
                    "-f",
                    "lavfi",
                    "-i",
                    "color=gray:s=128x96:r=50:d=0.2",
                    "-c:v",
                    "ffv1",
                    src,
                ],
                check=True,
            )
            means = []
            for amount in (0.0, 1.0):
                dst = Path(folder) / f"test-{amount}.mkv"
                c = settings("ogwt1974-studio") | dict(
                    codec="ffv1", hardware=False, luma_pickup=amount
                )
                self.assertEqual(render(src, dst, c, cuts=[0.1]), 10)
                data = sp.check_output(
                    [
                        *media.FF,
                        "-i",
                        dst,
                        "-vf",
                        "scale=1:1",
                        "-pix_fmt",
                        "gray",
                        "-f",
                        "rawvideo",
                        "-",
                    ]
                )
                means.append(np.frombuffer(data, np.uint8))
            np.testing.assert_allclose(*means, atol=3)
            self.assertGreater(means[1].mean(), 100)
