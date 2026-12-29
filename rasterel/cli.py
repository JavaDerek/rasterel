import argparse
import json
from pathlib import Path
import subprocess as sp
import sys

from .config import CHOICES, DEFAULTS, PRESETS, settings
from .media import worker
from .pipeline import render


def diagnostics(c):
    for tool in ("ffmpeg", "ffprobe"):
        print(sp.check_output([tool, "-version"], text=True).splitlines()[0])
    print("PAL:", worker("rasterel-pal"))
    sp.run([worker("rasterel-pal"), "true", "0", "comb"], stdin=sp.DEVNULL, check=True)
    sp.run(
        [worker("pbtest"), "--lag", *(["--require-hardware"] if c["hardware"] else [])],
        check=True,
    )


def main():
    parser = argparse.ArgumentParser(
        description="Render local SDR footage at PAL field cadence."
    )
    parser.add_argument("input", nargs="?", type=Path)
    parser.add_argument("output", nargs="?", type=Path)
    parser.add_argument("--config", type=Path)
    parser.add_argument("--preset", choices=PRESETS)
    parser.add_argument("--set", action="append", default=[], metavar="KEY=VALUE")
    for key in ("codec", "size", "aspect", "audio"):
        parser.add_argument("--" + key)
    parser.add_argument(
        "--cadence",
        choices=CHOICES["cadence"],
        help="input timing (repeat by default). 50i modes force the declared field order",
    )
    parser.add_argument("--interlaced", action="store_true")
    parser.add_argument(
        "--cut", action="append", default=[], type=float, metavar="SECONDS"
    )
    parser.add_argument("--seconds", type=float)
    parser.add_argument(
        "--batch",
        type=Path,
        help="JSON list of [input, output] paths relative to manifest",
    )
    parser.add_argument("--list-presets", action="store_true")
    parser.add_argument("--list-effects", action="store_true")
    parser.add_argument("--diagnostics", action="store_true")
    parser.add_argument("--benchmark", action="store_true")
    args = parser.parse_args()
    if args.list_presets:
        print(*PRESETS, sep="\n")
        return
    if args.list_effects:
        print(json.dumps(DEFAULTS, indent=2))
        return
    try:
        overrides = args.set + [
            f"{k}={getattr(args, k)}"
            for k in ("size", "codec", "aspect", "audio", "cadence")
            if getattr(args, k)
        ]
        if args.interlaced:
            overrides.append("interlaced=true")
        c = settings(args.preset, args.config, overrides)
        if args.diagnostics:
            diagnostics(c)
            return
        if args.benchmark:
            from .benchmark import benchmark

            print(json.dumps(benchmark(c), indent=2))
            return
        if args.batch:
            base = args.batch.parent
            jobs = [(base / a, base / b) for a, b in json.loads(args.batch.read_text())]
        elif args.input and args.output:
            jobs = [(args.input, args.output)]
        else:
            parser.error("supply input and output paths or --batch")
        for source, dest in jobs:
            count = render(source, dest, c, args.cut, args.seconds)
            print(f"{dest} ({count} input instants at 50 Hz)", file=sys.stderr)
    except (OSError, ValueError, TypeError, RuntimeError, sp.SubprocessError) as exc:
        parser.exit(1, f"rasterel: {exc}\n")


if __name__ == "__main__":
    main()
