"""Generate a silent 14-second 50p studio stress reel. Requires NumPy."""

import argparse
from pathlib import Path
import subprocess as sp

import numpy as np

from . import media
from .pipeline import process


def frames():
    y, x = np.ogrid[:576, :768]
    image = np.zeros((576, 768, 3), np.uint8)
    bars = (
        (191, 191, 191),
        (191, 191, 0),
        (0, 191, 191),
        (0, 191, 0),
        (191, 0, 191),
        (191, 0, 0),
        (0, 0, 191),
        (0, 0, 0),
    )
    patches = (
        (68, 40, 32),
        (112, 69, 51),
        (156, 99, 74),
        (195, 135, 102),
        (223, 174, 143),
        (160, 77, 24),
        (241, 169, 42),
        (234, 232, 226),
    )
    for i, (bar, patch) in enumerate(zip(bars, patches)):
        image[:156, i * 96 : (i + 1) * 96] = bar
        image[156:292, i * 96 : (i + 1) * 96] = patch
    image[292:368] = (x // 3)[:, :, None]
    image[368:440] = np.where((x < 384)[:, :, None], 48, 170)
    image[440:] = 100
    image[500, :384] = 175
    image[440:, 384:] = np.round(110 + 35 * np.cos((y[440:] - 440) * np.pi / 4))[
        :, :, None
    ]
    for _ in range(100):
        yield image

    for n in range(100):
        image.fill(0)
        pos = 56 + 6 * n
        for j, level in enumerate((32, 110, 155, 210, 255)):
            image[44 + 104 * j : 106 + 104 * j, pos : pos + 36] = level
        yield image

    for n in range(100):
        image.fill(21)
        r = np.hypot((x - 384) * 0.66, y - 288)
        inside = r < 221
        surface = (
            36
            + 0.11 * r
            + 5 * np.sin(r * 1.5)
            + 228 * np.exp(-((x - 72 - 6.3 * n) ** 2 + (y - 288) ** 2) / 120)
        )
        image[inside] = np.minimum(255, surface[inside, None] * [1.1, 1.02, 0.85])
        yield image

    for n in range(100):
        image.fill(29)
        r = np.hypot(x - 384, y - 275)
        disc = r < 231
        image[disc] = (196 + 8 * np.cos(r[disc, None] * 1.8)) * [1.08, 1, 0.79]
        image[(r > 22) & (r < 27)] = 64
        image[r < 12] = 249
        angle = 0.68 * np.sin(2 * np.pi * n / 25)
        u, v = np.cos(angle), np.sin(angle)
        length = (548 - y) * u + (x - 384) * v
        width = np.abs((x - 384) * u - (548 - y) * v)
        image[(length >= 0) & (length < 431) & (width < 5)] = (74, 47, 32)
        image[(length - 430) ** 2 + width**2 < 81] = (117, 77, 43)
        yield image

    for n in range(100):
        image.fill(14)
        phase = (x + 9 * n) % 256
        image[:, (phase[0] > 114) & (phase[0] < 120)] = 81
        for j, colour in enumerate(((255, 254, 239), (231, 143, 41), (169, 209, 255))):
            image[(phase - 117) ** 2 + (y - 100 - 187 * j) ** 2 < 26**2] = colour
        yield image

    for n in range(100):
        image.fill(0)
        if 10 <= n < 50 or 72 <= n < 74:
            for i, level in enumerate((32, 110, 155, 255)):
                image[:, 192 * i : 192 * (i + 1)] = level
            image[340:490, 576:] = (255, 144, 40)
        yield image

    for n in range(100):
        image.fill(94)
        pos = 318 + round(250 * np.sin(n * np.pi / 48))
        for j, colour in enumerate(((208, 29, 17), (20, 168, 49), (49, 69, 227))):
            image[42 + 175 * j : 175 + 175 * j, pos : pos + 125] = colour
        # Six fine strings and two frets crossing the moving patches.
        v = y + 0.42 * x
        for j in range(6):
            image[np.abs(v - 389 - 13 * j) < 0.9] = 203
        image[((x == 312) | (x == 412)) & (v > 380) & (v < 470)] = 41
        yield image


def generate(dest):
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
        dest,
    ]
    with process(cmd, stdin=sp.PIPE) as encoder:
        for frame in frames():
            encoder.stdin.write(frame.tobytes())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path)
    generate(parser.parse_args().output)
