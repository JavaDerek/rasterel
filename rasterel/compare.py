"""Render short comparisons with identical timing and a contact sheet with a row index."""

import argparse
from pathlib import Path
import subprocess as sp

from .config import PRESETS, settings
from .media import FF
from .pipeline import render


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path)
    parser.add_argument("directory", type=Path)
    parser.add_argument(
        "looks", nargs="+", help="preset names or TOML paths, in sheet row order"
    )
    parser.add_argument("--seconds", type=float, default=2.0)
    parser.add_argument(
        "--reference", type=Path, help="include a local reference as the last row"
    )
    args = parser.parse_args()
    args.directory.mkdir(parents=True, exist_ok=False)
    rows = []
    for i, name in enumerate(args.looks, 1):
        c = settings(name) if name in PRESETS else settings(config=Path(name))
        clip = args.directory / f"{i:02}.mkv"
        render(args.source, clip, c, seconds=args.seconds)
        rows += ["-i", str(clip)]
    if args.reference:
        rows += ["-i", str(args.reference.resolve(strict=True))]
        args.looks.append(f"reference {args.reference}")
    graph = []
    for i in range(len(args.looks)):
        graph.append(
            f"[{i}:v]bwdif=deint=interlaced,setpts=PTS-STARTPTS,trim=duration={args.seconds},"
            f"fps=4/{args.seconds}:round=up,scale=320:240:force_original_aspect_ratio=decrease:reset_sar=1,"
            f"pad=320:240:(ow-iw)/2:(oh-ih)/2,setsar=1,tile=4x1[row{i}]"
        )
    graph.append(
        "".join(f"[row{i}]" for i in range(len(args.looks)))
        + (f"vstack=inputs={len(args.looks)}" if len(args.looks) > 1 else "null")
    )
    sp.run(
        [
            *FF,
            *rows,
            "-filter_complex",
            ";".join(graph),
            "-frames:v",
            "1",
            str(args.directory / "contact.png"),
        ],
        check=True,
    )
    (args.directory / "rows.txt").write_text(
        "\n".join(f"{i:02} {x}" for i, x in enumerate(args.looks, 1)) + "\n"
    )


if __name__ == "__main__":
    main()
