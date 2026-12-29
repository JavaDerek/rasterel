"""Six seconds of generated 50 Hz motion, pulse and overload stimuli."""

import argparse
from pathlib import Path
import subprocess as sp

import numpy as np

from . import media
from .pipeline import process

LEVELS = (0, 32, 64, 96, 110, 128, 155, 180, 200, 220, 240, 255)


def frames():
    _, x = np.ogrid[:576, :768]
    for n in range(300):
        shot, t = divmod(n, 50)
        a = np.zeros((576, 768, 3), np.uint8)
        if shot == 0 and t in (10, 25):
            for j, level in enumerate(
                (32, 110, 155, 255, (255, 175, 95), (85, 184, 255))
            ):
                a[:512, 128 * j : 128 * (j + 1)] = level
        if shot == 1:
            a[156:356, 32 + 13 * t : 96 + 13 * t] = 255
        if shot == 2:
            a[:512] = (37, 39, 41)
            stripe = np.exp(-(((x - (41 + 14 * t)) / 3.5) ** 2))
            a[105:408] = np.minimum(
                255, [56, 55, 49] + stripe[:, :, None] * [217, 210, 196]
            )
        if shot == 3:
            a[:512] = 100
            a[156:356, 32 + 13 * t : 96 + 13 * t] = 182
        if shot == 4:
            pos = 20 * t - 105
            a[112:400, max(0, pos) : max(0, pos + 100)] = (255, 240, 219)
        if shot == 5 and t < 30:
            for j, level in enumerate(LEVELS):
                a[:512, j * 64 : (j + 1) * 64] = level
        # A sub-overload timing mark moves two pixels on every sample,
        # outside the measurement apertures and through all six tests.
        a[540:562, 46 + 2 * n : 66 + 2 * n] = 135
        yield a


def generate(path):
    cmd = [
        *media.FF,
        "-n",
        "-f",
        "rawvideo",
        "-s",
        "768x576",
        "-r",
        "50",
        "-pix_fmt",
        "rgb24",
        "-i",
        "-",
        "-c:v",
        "ffv1",
        "-pix_fmt",
        "bgr0",
        path,
    ]
    with process(cmd, stdin=sp.PIPE) as proc:
        for a in frames():
            proc.stdin.write(a.tobytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("path", type=Path)
    generate(parser.parse_args().path)
