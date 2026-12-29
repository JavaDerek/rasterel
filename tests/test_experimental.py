"""Camera-side colour, PAL isolation and pre-camera timing regressions."""

from pathlib import Path
import subprocess as sp
import tempfile
import unittest

import numpy as np

from rasterel import media, response
from rasterel.config import settings
from rasterel.pipeline import render


class Experimental(unittest.TestCase):
    def test_opt_in(self):
        old = settings("ogwt1974-master")
        new = settings("ogwt1974-experimental")
        self.assertFalse(response.enabled(old))
        self.assertEqual(
            [
                old[k]
                for k in (
                    "registration",
                    "chroma_alignment",
                    "cross_colour_reduction",
                    "cross_luma_reduction",
                )
            ],
            [1, 0, 0, 0],
        )
        self.assertEqual(old["cadence"], new["cadence"])
        for k in (
            "decoder",
            "comb_mix",
            "shutter",
            "lag",
            "beam",
            "optics",
            "aperture",
        ):
            self.assertEqual(old[k], new[k])
        for bad in (
            "highlight=-1",
            "registration=9.5",
            "cadence=bad",
            "cream=nan",
            "drive_knee=0.6",
            "comb_mix=0.3",
            "decoder=notch",
        ):
            with self.assertRaises(ValueError):
                settings("ogwt1974-experimental", overrides=[bad])

    def test_colour_limits(self):
        new = settings("ogwt1974-experimental")
        for grey in (0, 0.05, 0.2, 0.5):
            np.testing.assert_allclose(
                response.response([grey] * 3, new), [grey] * 3, atol=1e-8
            )
        r, g, b = response.response((0.6, 0.36, 0.23), new)
        self.assertGreater(r - b, 0.4)
        self.assertGreater(g, b)
        for v in np.ndindex(7, 7, 7):
            rgb = response.response(np.array(v) / 6, new)
            self.assertGreaterEqual(min(rgb), -1e-7)
            self.assertLessEqual(max(rgb), 1 + 1e-7)
        white = response.response([1.0] * 3, new)
        self.assertGreater(min(white), 0.94)
        self.assertLess(max(white), 1)

    def test_colour_alignment_and_no_four_line_echo(self):
        pix = np.full((288, 924, 4), [100, 100, 100, 255], np.uint8)
        pix[:, 460:, :3] = [162, 80, 177]
        pix[100, :350, :3] = 220
        cfg = settings("ogwt1974-experimental")

        def separation(amount):
            cmd = list(media.studio(cfg | {"chroma_alignment": amount}))[-1]
            result = sp.check_output(cmd, input=pix.tobytes())
            img = np.frombuffer(result, np.uint8).reshape(pix.shape)[:, :, :3]
            profile = img[:, 100:310].mean((1, 2))
            self.assertGreater(profile[100], 215)
            for j in (98, 102):
                self.assertAlmostEqual(profile[j], 100, delta=2)
            r, g, b = img.mean(axis=0).T
            y = 0.299 * r + 0.587 * g + 0.114 * b

            def half(v):
                return np.argmax(v[420:500] > (v[420] + v[499]) * 0.5)

            return abs(half(b - y) - half(r - y))

        self.assertGreaterEqual(separation(0), 3)
        self.assertLessEqual(separation(cfg["chroma_alignment"]), 1)

    def test_combined_response_and_recovery(self):
        with tempfile.TemporaryDirectory() as tmp:
            src = Path(tmp) / "pulse.mkv"
            dst = Path(tmp) / "output.mkv"
            pixels = np.zeros((25, 128, 160, 3), np.uint8)
            pixels[:16, :, :80] = 110
            pixels[:16, :, 80:] = 255
            sp.run(
                [
                    *media.FF,
                    "-f",
                    "rawvideo",
                    "-s",
                    "160x128",
                    "-r",
                    "50",
                    "-pix_fmt",
                    "rgb24",
                    "-i",
                    "-",
                    "-c:v",
                    "ffv1",
                    src,
                ],
                input=pixels.tobytes(),
                check=True,
            )
            cfg = settings("ogwt1974-experimental") | dict(hardware=False, codec="ffv1")
            self.assertEqual(render(src, dst, cfg), 25)
            raw = sp.check_output(
                [*media.FF, "-i", dst, "-pix_fmt", "gray", "-f", "rawvideo", "-"]
            )
            a = np.frombuffer(raw, np.uint8).reshape(25, 576, 768)
            mid, white = a[:, 280, 190], a[:, 280, 580]
            self.assertAlmostEqual(mid[14].item(), 126, delta=4)
            self.assertTrue(240 <= white[14] < 255)
            self.assertLess(mid[17], 4)
            self.assertGreater(white[18], 50)
            self.assertLess(white[-1], 5)

    def test_50p_preserved_and_mci_cut(self):
        opt = settings("bypass") | dict(cadence="mci", size="160x128", codec="ffv1")
        with tempfile.TemporaryDirectory() as tmp:
            for rate, levels in [(50, np.arange(20) * 10), (25, [75] * 6 + [81] * 14)]:
                src = Path(tmp) / f"{rate}.mkv"
                dst = Path(tmp) / f"out-{rate}.mkv"
                frames = np.broadcast_to(
                    np.asarray(levels, np.uint8)[:, None, None], (20, 128, 160)
                )
                sp.run(
                    [
                        *media.FF,
                        "-f",
                        "rawvideo",
                        "-s",
                        "160x128",
                        "-r",
                        str(rate),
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
                meta = media.probe(src)[0]
                graph = media.cadence(meta, opt, cuts=[0.24])
                self.assertEqual("minterpolate" in graph, rate == 25)
                render(src, dst, opt, cuts=[0.24])
                raw = sp.check_output(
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
                np.testing.assert_allclose(
                    np.frombuffer(raw, np.uint8), np.repeat(levels, 50 // rate), atol=2
                )
