"""Generate and measure a two-second 50p equipment test. Requires NumPy."""

import argparse
import json
from pathlib import Path
import subprocess as sp

import numpy as np

from .media import FF, probe
from .pipeline import process

W, H = 768, 576
FREQUENCIES = [0.25, 0.5, 1.0, 1.5, 2.0, 3.0, 4.0, 5.0]


def generate(dest):
    x = np.arange(W)
    y = np.arange(H)[:, None]
    frame = np.zeros((H, W, 3), np.uint8)
    frame[:40] = np.array(
        [[192 * (1 - ((i >> b) & 1)) for b in (2, 1, 0)] for i in range(8)]
    )[x // 96]
    frame[40:80] = (x / 3)[:, None]
    frame[80:120] = np.where(x < 384, 45, 175)[:, None]
    for j, mhz in enumerate(FREQUENCIES):
        wave = 44 * np.sin(2 * np.pi * round(mhz * 52) * x / W)
        for base, vector in [(120, [1, 1, 1]), (248, [0, -0.114 / 0.587, 1])]:
            start = base + 16 * j
            frame[start : start + 16] = 112 + wave[:, None] * vector
    cmd = [
        *FF,
        "-f",
        "rawvideo",
        "-pix_fmt",
        "rgb24",
        "-s",
        "768x576",
        "-r",
        "50",
        "-i",
        "-",
        "-f",
        "lavfi",
        "-i",
        r"aevalsrc=if(eq(n\,48000)\,0.8\,0):s=48000:d=2",
        "-c:a",
        "pcm_s16le",
        "-c:v",
        "ffv1",
        "-pix_fmt",
        "bgr0",
        "-n",
        str(dest),
    ]
    with process(cmd, stdin=sp.PIPE) as p:
        for n in range(100):
            frame[376:] = 0
            if n < 50:
                frame[380:418, 36:125] = 255
                frame[380:418, 125:250] = 155
                for k, color in enumerate(([255] * 3, [255, 25, 8])):
                    left = 280 + 8 * n
                    frame[380 + 24 * k : 399 + 24 * k, left : left + 16] = color
            else:
                # Abrupt change to moving, coloured pools of stage light.
                for channel in range(3):
                    r2 = (x - 460 - 110 * np.sin(0.13 * n + channel * 2)) ** 2 + (
                        y[376:464] - 410
                    ) ** 2
                    frame[376:464, :, channel] = 255 * np.exp(-r2 / 1400)
            frame[466:510, 40 + 6 * n : 48 + 6 * n] = 145
            frame[512:] = (abs(x - y[512:] + 450 - 5 * n) < 3)[:, :, None] * 180
            p.stdin.write(frame.tobytes())


def bandwidth(rgb, base):
    values = []
    for j, mhz in enumerate(FREQUENCIES):
        row = rgb[base + 16 * j + 5 : base + 16 * j + 11].mean(0)
        luma = row @ [0.299, 0.587, 0.114]
        signal = luma if base == 120 else row[:, 2] - luma
        values.append(abs(np.fft.rfft(signal)[round(mhz * 52)]))
    response = np.array(values) / values[0]
    below = np.where(response < 2**-0.5)[0]
    return dict(
        relative_amplitude=response.round(3).tolist(),
        first_below_minus3dB_MHz=FREQUENCIES[below[0]] if below.size else None,
    )


def measure(path):
    v, audio, _ = probe(path)
    if (v["width"], v["height"]) != (W, H):
        raise ValueError("measure the 768x576 chart at original geometry")
    positions, white, tail, mid = [], [], [], []
    cmd = [
        *FF,
        "-i",
        str(path),
        "-vf",
        "bwdif=deint=interlaced:mode=send_field",
        "-fps_mode",
        "passthrough",
        "-pix_fmt",
        "rgb24",
        "-f",
        "rawvideo",
        "-",
    ]
    with process(cmd, stdout=sp.PIPE) as p:
        while data := p.stdout.read(W * H * 3):
            n = len(positions)
            im = np.frombuffer(data, np.uint8).reshape(H, W, 3)
            if n == 30:
                rgb = im.astype(float)
            positions.append(int(np.argmax(im[477:496, :, 1].mean(0))))
            white.append(im[390:408, 55:100].mean())
            mid.append(im[390:408, 165:210].mean())
            if 30 <= n <= 42:
                tail.append(im[385:394, 524:528, 1].mean())
    edge = rgb[92:109].mean(0)
    top = edge[450:500].mean()
    bottom = edge[280:320].mean()
    steps = []
    for row in edge.T:
        level = (row[300] + row[475]) / 2
        i = int(np.argmax(row > level))
        steps.append(
            round(float(i - 1 + (level - row[i - 1]) / (row[i] - row[i - 1])), 3)
        )
    sound = np.frombuffer(
        sp.check_output(
            [
                *FF,
                "-i",
                str(path),
                "-vn",
                "-t",
                "2.1",
                "-ar",
                "48000",
                "-ac",
                "1",
                "-f",
                "s16le",
                "-",
            ]
        ),
        "<i2",
    )
    click = np.argmax(abs(sound.astype(float))) / 48000 + float(
        audio[0].get("start_time", 0)
    )
    cut = next(i for i in range(48, 60) if mid[i] < mid[45] * 0.5) / 50 + float(
        v.get("start_time", 0)
    )
    return dict(
        samples_MHz=FREQUENCIES,
        luma=bandwidth(rgb, 120),
        blue_minus_luma=bandwidth(rgb, 248),
        overshoot_percent=round(
            float(100 * (edge[384:420].mean(1).max() - top) / (top - bottom)), 2
        ),
        step_rgb_x=steps,
        ramp_fraction_at_254=float((rgb[50:70, :, 1] >= 254).mean()),
        white_cut_levels=np.round(white[49:60], 1).tolist(),
        moving_highlight_levels=np.round(tail, 1).tolist(),
        tail_above_10_codes_ms=20 * sum(int(t > 10) for t in tail[1:]),
        field_instants=len(positions),
        advancing_steps=int((np.diff(positions) > 0).sum()),
        audio_error_ms=round(
            float((click - 1 - float(v.get("start_time", 0))) * 1000), 3
        ),
        click_minus_cut_ms=round(float((click - cut) * 1000), 3),
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("operation", choices=["generate", "measure"])
    parser.add_argument("path", type=Path)
    args = parser.parse_args()
    if args.operation == "generate":
        generate(args.path)
    else:
        print(json.dumps(measure(args.path), indent=2))
