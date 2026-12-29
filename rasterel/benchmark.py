"""Local stage throughput and end-to-end memory sampling on Linux."""

import os
from pathlib import Path
import shutil
import subprocess as sp
from tempfile import TemporaryDirectory
import threading
import time
import xml.etree.ElementTree as ET

from . import media as m
from .pipeline import render, process


def monitor(stop, result):
    pid = os.getpid()
    children = Path(f"/proc/{pid}/task/{pid}/children")
    nvidia = shutil.which("nvidia-smi")
    while not stop.wait(0.05):
        pids = children.read_text().split() + [str(pid)]
        rss = 0
        for child in pids:
            try:
                for row in Path(f"/proc/{child}/status").read_text().splitlines():
                    if row.startswith("VmRSS:"):
                        rss += int(row.split()[1])
            except OSError:
                pass
        result["peak_summed_rss_MiB"] = max(
            result.get("peak_summed_rss_MiB", 0), round(rss / 1024, 1)
        )
        if nvidia:
            try:
                xml = ET.fromstring(sp.check_output([nvidia, "-q", "-x"], timeout=2))
                used = sum(
                    int(p.findtext("used_memory").split()[0])
                    for p in xml.iter("process_info")
                    if p.findtext("pid") in pids
                )
                if used:
                    result["peak_gpu_MiB"] = max(result["peak_gpu_MiB"] or 0, used)
            except (sp.SubprocessError, ValueError, ET.ParseError):
                nvidia = None


def benchmark(c):
    if not c["camera"] or not c["pal"]:
        raise ValueError("benchmark requires camera and PAL")
    count = 200
    result = {"input": "1080p50 H.264", "settings": c, "peak_gpu_MiB": None}
    with TemporaryDirectory() as d:
        src = Path(d) / "source.mp4"
        dst = Path(d) / "result.mkv"
        sp.run(
            [
                *m.FF,
                "-f",
                "lavfi",
                "-i",
                "testsrc2=size=1920x1080:rate=50:duration=4",
                "-c:v",
                "libx264",
                "-preset",
                "ultrafast",
                str(src),
            ],
            check=True,
        )
        meta = m.probe(src)

        def rate(name, cmd, data=None):
            start = time.perf_counter()
            with process(
                cmd, stdin=sp.PIPE if data else sp.DEVNULL, stdout=sp.DEVNULL
            ) as p:
                if data:
                    for _ in range(count):
                        p.stdin.write(data)
            result[name] = round(count / (time.perf_counter() - start), 2)

        rate("decode_fps", [*m.FF, "-i", str(src), "-f", "null", "-"])
        rate("decode_prepare_fps", m.decode(src, meta[0], c))
        frame = sp.check_output(
            [*m.decode(src, meta[0], c)[:-1], "-frames:v", "1", "-"]
        )
        field = b"".join(frame[i : i + 4 * m.W] for i in range(0, len(frame), 8 * m.W))
        rate("camera_pipe_fps", m.camera(c), frame)
        rate("pal_fields_per_s", list(m.studio(c))[-1], field)
        rate(
            "delivery_fields_per_s",
            m.encode(src, Path(d) / "encode.mkv", meta, c, None),
            field,
        )
        stop = threading.Event()
        sampler = threading.Thread(target=monitor, args=(stop, result))
        sampler.start()
        try:
            start = time.perf_counter()
            n = render(src, dst, c)
            elapsed = time.perf_counter() - start
            result.update(
                frames=n,
                wall_seconds=round(elapsed, 3),
                end_to_end_fps=round(n / elapsed, 2),
            )
        finally:
            stop.set()
            sampler.join()
    return result
