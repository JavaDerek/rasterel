"""Bounded streaming and atomic publication on the destination filesystem."""

from contextlib import contextmanager, ExitStack
import math
import os
from pathlib import Path
import subprocess as sp
from tempfile import TemporaryDirectory

from . import media as m
from .response import cube


@contextmanager
def process(cmd, **kwargs):
    env = os.environ.copy()
    env.setdefault("RAYON_NUM_THREADS", "4")
    p = sp.Popen(cmd, env=env, **kwargs)
    try:
        yield p
        if p.stdin:
            p.stdin.close()
        if p.wait():
            raise sp.CalledProcessError(p.returncode, cmd)
    finally:
        if p.poll() is None:
            p.kill()
            p.wait()
        if p.stdout:
            p.stdout.close()
        if p.stdin and not p.stdin.closed:
            try:
                p.stdin.close()
            except BrokenPipeError:
                pass


def draw(tube, frame):
    tube.stdin.write(frame)
    tube.stdin.flush()
    result = tube.stdout.read(len(frame))
    if len(result) != len(frame):
        raise RuntimeError("short frame from pbtest")
    return result


def exposure_tables(shutter):
    """Redistribute the two 20 ms contributions without changing steady exposure."""
    # prepare() caps RGB at 160 and forces opaque RGBA. A power of 1.5
    # converts this drive to charge. Preserve byte 255 (the alpha channel).
    return tuple(
        bytes(
            255 if v == 255 else min(254, round(v * weight ** (1 / 1.5)))
            for v in range(256)
        )
        for weight in (1 + shutter, 1 - shutter)
    )


def expose(frame, parity, tables):
    if not tables:
        return frame
    stride = m.W * 4
    return b"".join(
        frame[i * stride : (i + 1) * stride].translate(tables[(i & 1) ^ parity])
        for i in range(m.H)
    )


def fourth_drives(frame):
    # Reconstitute two opaque RGBA inputs. Replicate the panchromatic
    # drive to run one independent greyscale store in the same shader.
    mono = bytearray(b"\xff" * len(frame))
    colour = bytearray(frame)
    light = frame[3::4]
    for channel in range(3):
        mono[channel::4] = light
    colour[3::4] = b"\xff" * len(light)
    return colour, mono


def combine_pickups(colour, mono, parity, amount):
    # Only the fresh scan rows are consumed. Add a common-mode correction
    # in readout space so channel differences are unchanged until clipping.
    try:
        import numpy as np
    except ImportError as exc:
        raise RuntimeError("luma_pickup needs NumPy from the studio extra") from exc

    def scan(frame):
        return np.frombuffer(frame, np.uint8).reshape(m.H, m.W, 4)[parity::2]

    result = scan(colour).copy()
    rgb = result[:, :, :3].astype(np.float32)
    y = rgb @ np.array([0.299, 0.587, 0.114], np.float32)
    delta = (scan(mono)[:, :, 1] - y) * amount
    result[:, :, :3] = np.rint((rgb + delta[:, :, None]).clip(0, 255))
    return result.tobytes()


def fields(source, sink, c, cuts):
    stride = m.W * 4
    n = 0
    tables = exposure_tables(c["shutter"]) if c["shutter"] else None
    with ExitStack() as tubes:
        while frame := source.read(stride * m.H):
            if len(frame) != stride * m.H:
                raise RuntimeError("short frame from decoder")
            if c["luma_pickup"]:
                frame, light = fourth_drives(frame)
            if c["camera"]:
                if n == 0 or n in cuts:
                    tubes.close()
                    tube = tubes.enter_context(
                        process(m.camera(c), stdin=sp.PIPE, stdout=sp.PIPE)
                    )
                    if c["luma_pickup"]:
                        luma = tubes.enter_context(
                            process(m.camera(c), stdin=sp.PIPE, stdout=sp.PIPE)
                        )
                    # GL row zero is at the bottom. Prime the bottom field so
                    # the next pass reads the top rows with both exposures.
                    for parity in (1, 0) if n % 2 else (1,):
                        draw(tube, expose(frame, parity, tables))
                        if c["luma_pickup"]:
                            draw(luma, expose(light, parity, tables))
                frame = draw(tube, expose(frame, n % 2, tables))
            if c["luma_pickup"]:
                grey = draw(luma, expose(light, n % 2, tables))
                field = combine_pickups(frame, grey, n % 2, c["luma_pickup"])
            else:
                field = b"".join(
                    frame[i : i + stride]
                    for i in range((n % 2) * stride, len(frame), 2 * stride)
                )
            sink.write(field)
            n += 1
        if not n:
            raise ValueError("empty video")
        if n % 2:
            sink.write(field)
    return n


def render(src, dest, c, cuts=(), seconds=None):
    src, dest = Path(src).resolve(strict=True), Path(dest).absolute()
    if dest.exists() or dest.is_symlink():
        raise FileExistsError(f"refusing to replace {dest}")
    if seconds is not None and (not math.isfinite(seconds) or seconds < 0.04):
        raise ValueError("preview duration must be at least 0.04 seconds")
    if any(t < 0 or not math.isfinite(t) for t in cuts):
        raise ValueError("cuts require nonnegative seconds")
    streams = m.probe(src)
    with TemporaryDirectory(dir=dest.parent, prefix=".rasterel-") as work:
        tmp = Path(work) / ("render" + dest.suffix)
        cmd = m.decode(src, streams[0], c, seconds, cuts)
        if m.direct(c):
            sp.run(m.encode(src, tmp, streams, c, seconds, cuts), check=True)
            video, audio, _ = m.probe(tmp, count=True)
            n = int(video.get("nb_read_packets", 0))
            if not n:
                raise ValueError("empty video")
            expected = n
        else:
            with ExitStack() as chain:
                decoder = chain.enter_context(process(cmd, stdout=sp.PIPE))
                previous = None
                lut = chain.enter_context(cube(c))
                for cmd in [*m.studio(c, lut), m.encode(src, tmp, streams, c, seconds)]:
                    last = cmd[-1] == str(tmp)
                    child = chain.enter_context(
                        process(
                            cmd,
                            stdin=previous or sp.PIPE,
                            stdout=None if last else sp.PIPE,
                        )
                    )
                    if previous is None:
                        sink = child.stdin
                    else:
                        previous.close()
                    previous = child.stdout
                n = fields(decoder.stdout, sink, c, {round(t * 50) for t in cuts})
                sink.close()
            video, audio, _ = m.probe(tmp, count=True)
            expected = (n + 1) // 2 if c["interlaced"] else n + n % 2
            if not c["interlaced"] and m.field_limit(streams[0], seconds) == n:
                expected = n
        # Demuxers can report clean EOF even for a file cut off mid-stream.
        # Allow one field pair for container rounding and final sample timing.
        declared = m.field_limit(streams[0], seconds)
        if declared and n + 2 < declared:
            raise RuntimeError(
                f"early end of video after {n} fields, expected about {declared}"
            )
        if int(video.get("nb_read_packets", 0)) != expected:
            raise RuntimeError(
                f"expected {expected} frames, got {video.get('nb_read_packets')}"
            )
        if c["audio"] != "none" and len(audio) != len(streams[1]):
            raise RuntimeError("missing output audio")
        os.link(tmp, dest)
    return n
